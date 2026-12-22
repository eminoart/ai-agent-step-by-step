"""실습용 서버를 내 컴퓨터에 띄웠다가 함께 끝낸다."""

import os
import secrets
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(port: int, process: subprocess.Popen) -> None:
    for _ in range(100):
        if process.poll() is not None:
            raise RuntimeError(f"서버가 바로 끝남: {process.args}")
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.1)
    raise TimeoutError(f"{port}번 포트가 열리지 않음")


@contextmanager
def background(
    module: str, *args: str, port: int, env: dict[str, str]
) -> Iterator[None]:
    """python -m module을 띄우고, 포트가 열리면 넘겨준다."""
    process = subprocess.Popen(
        [sys.executable, "-m", module, *args], env={**os.environ, **env}
    )
    try:
        wait_for(port, process)
        yield
    finally:
        process.terminate()
        process.wait(timeout=10)


@contextmanager
def shipping_api() -> Iterator[dict[str, str]]:
    """배송 REST API를 띄우고, 부르는 서버가 쓸 환경 변수를 준다."""
    port = free_port()
    key = secrets.token_hex(16)  # 실행할 때마다 새로 만드는 키
    env = {"SHIPPING_API_KEY": key, "SHIPPING_API_PORT": str(port)}
    with background("mulpure.shipping_api", port=port, env=env):
        yield {
            "SHIPPING_API_KEY": key,
            "SHIPPING_API_URL": f"http://127.0.0.1:{port}",
        }
