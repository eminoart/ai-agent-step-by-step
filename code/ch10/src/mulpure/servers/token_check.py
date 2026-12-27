"""사내 MCP 서버가 함께 쓰는 토큰 확인."""

import httpx2
import jwt
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings


class TokenCheck:
    """인증 서버의 공개 키로 서명, 발급한 곳, 만료, 대상을 확인한다."""

    def __init__(
        self, issuer: str, audience: str, check_audience: bool = True
    ):
        self.issuer = issuer
        self.audience = audience  # 이 서버의 주소
        self.check_audience = check_audience
        self.key: jwt.PyJWK | None = None

    async def verify_token(self, token: str) -> AccessToken | None:
        if self.key is None:
            async with httpx2.AsyncClient() as http:
                answer = await http.get(f"{self.issuer}/jwks")
            self.key = jwt.PyJWK(answer.json()["keys"][0])
        try:
            claims = jwt.decode(
                token, self.key, algorithms=["ES256"], issuer=self.issuer,
                audience=self.audience,
                options={
                    "require": ["exp", "aud", "sub", "scope", "client_id"],
                    "verify_aud": self.check_audience,
                    # 대상이 여럿인 토큰은 받지 않음. 서버마다 따로 받게 함
                    "strict_aud": True,
                },
            )
        except jwt.InvalidTokenError:
            return None  # 401로 이어짐. 까닭은 밖에 알리지 않음
        if not isinstance(claims["scope"], str):
            return None
        return AccessToken(
            token=token, client_id=claims["client_id"],
            subject=claims["sub"], scopes=claims["scope"].split(),
            expires_at=claims["exp"], resource=claims["aud"], claims=claims,
        )


def auth_settings(issuer: str, url: str, scope: str) -> AuthSettings:
    return AuthSettings(
        issuer_url=issuer,
        resource_server_url=url,
        required_scopes=[scope],
        # 대상은 TokenCheck가 이미 확인하므로 SDK는 다시 보지 않음
        validate_token_resource=False,
    )
