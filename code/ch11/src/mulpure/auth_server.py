"""로컬 모의 인증 서버. 완성된 코드로 주며, 만드는 법은 다루지 않는다.

실무에서는 회사의 인증 시스템을 쓴다. 여기서는 시험에 필요한 세 가지만 한다.
- /jwks: 토큰을 확인할 공개 키
- /token: 클라이언트 자신의 토큰, 다른 사람을 대신하는 토큰(RFC 8693)
- /requests/번호/token: 신청 창구가 신청자를 확인했다는 짧은 토큰
"""

import json
import secrets
import time
from base64 import b64decode
from collections.abc import Callable

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"
ACCESS_TOKEN = "urn:ietf:params:oauth:token-type:access_token"
LIFETIME = 300  # 초


class Refused(Exception):
    pass


class AuthServer:
    def __init__(self, url: str, author_of: Callable[[str], str | None]):
        self.url = url
        self.author_of = author_of  # 신청 번호 -> 로그인해서 신청한 직원
        self.key = ec.generate_private_key(ec.SECP256R1())
        # 클라이언트마다 비밀값과, 자원마다 받을 수 있는 범위
        self.secrets: dict[str, str] = {}
        self.allowed: dict[str, dict[str, set[str]]] = {}
        self.app = Starlette(routes=[
            Route("/jwks", self.jwks),
            Route("/token", self.token, methods=["POST"]),
            Route(
                "/requests/{request_id}/token", self.request_token,
                methods=["POST"],
            ),
        ])

    def add_client(self, name: str, allowed: dict[str, set[str]]) -> str:
        """클라이언트를 등록하고 이번 실행에서만 쓰는 비밀값을 준다."""
        self.allowed[name] = allowed
        self.secrets[name] = secrets.token_hex(16)
        return self.secrets[name]

    def issue(
        self, sub: str, aud: str, scope: str, client_id: str,
        lifetime: int = LIFETIME, **claims,
    ) -> str:
        now = int(time.time())
        body = {
            "iss": self.url, "sub": sub, "aud": aud, "scope": scope,
            "client_id": client_id, "iat": now, "exp": now + lifetime,
            "jti": secrets.token_hex(8), **claims,
        }
        return jwt.encode(body, self.key, "ES256", headers={"kid": "k1"})

    async def jwks(self, request: Request) -> JSONResponse:
        algorithm = jwt.algorithms.ECAlgorithm
        public = json.loads(algorithm.to_jwk(self.key.public_key()))
        return JSONResponse({"keys": [
            {**public, "kid": "k1", "use": "sig", "alg": "ES256"}
        ]})

    def client(self, request: Request) -> str:
        """HTTP Basic으로 온 클라이언트 이름과 비밀값을 확인한다."""
        header = request.headers.get("authorization", "")
        kind, _, value = header.partition(" ")
        try:
            name, _, secret = b64decode(value).decode().partition(":")
        except ValueError:
            name, secret = "", ""
        known = self.secrets.get(name, "")
        if kind != "Basic" or not known:
            raise Refused("invalid_client")
        if not secrets.compare_digest(known.encode(), secret.encode()):
            raise Refused("invalid_client")
        return name

    async def token(self, request: Request) -> JSONResponse:
        try:
            name = self.client(request)
            form = await request.form()
            aud, scope = str(form.get("resource")), str(form.get("scope"))
            if aud not in self.allowed[name]:
                raise Refused("invalid_target")
            if not set(scope.split()) <= self.allowed[name][aud]:
                raise Refused("invalid_scope")
            if form.get("grant_type") == "client_credentials":
                token = self.issue(name, aud, scope, name)
            elif form.get("grant_type") == EXCHANGE:
                who = self.subject(str(form.get("subject_token")), name)
                token = self.issue(aud=aud, scope=scope, client_id=name, **who)
            else:
                raise Refused("unsupported_grant_type")
        except Refused as error:
            status = 401 if str(error) == "invalid_client" else 400
            return JSONResponse({"error": str(error)}, status_code=status)
        return JSONResponse({
            "access_token": token, "issued_token_type": ACCESS_TOKEN,
            "token_type": "Bearer", "expires_in": LIFETIME, "scope": scope,
        })

    def subject(self, token: str, client_name: str) -> dict:
        """누구를 위한 토큰인지 보고, 누가 대신하는지(act)를 더한다."""
        try:
            claims = jwt.decode(
                token, self.key.public_key(), ["ES256"],
                audience=self.url, issuer=self.url,
            )
        except jwt.InvalidTokenError:
            raise Refused("invalid_request")
        if claims.get("may_act", {}).get("sub") != client_name:
            raise Refused("invalid_request")  # 대신해도 되는 상대가 아님
        return {
            "sub": claims["sub"], "act": {"sub": client_name},
            "request_id": claims["request_id"],
        }

    async def request_token(self, request: Request) -> JSONResponse:
        try:
            name = self.client(request)
        except Refused as error:
            return JSONResponse({"error": str(error)}, status_code=401)
        request_id = request.path_params["request_id"]
        author = self.author_of(request_id)
        if author is None:
            return JSONResponse({"error": "not_found"}, status_code=404)
        token = self.issue(
            author, self.url, "", "request-desk",
            may_act={"sub": name}, request_id=request_id,
        )
        return JSONResponse({"token": token})
