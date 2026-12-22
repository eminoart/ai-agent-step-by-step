"""언어마다 서버와 계산 프로그램을 띄우는 명령."""

import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from mcp import StdioServerParameters

from agentkit.mcp_client import Server
from mulpure.local import free_port, wait_for

ROOT = Path(__file__).parents[1]
# 윈도우는 경로를 ;로, 나머지는 :로 잇는다
JAVA = ["java", "-cp", os.pathsep.join(
    [f"{ROOT}/java/target/classes", f"{ROOT}/java/target/lib/*"])]
CSHARP = ["dotnet", f"{ROOT}/csharp/bin/Release/net10.0/Orders.dll"]
SPRING_JAR = ROOT / "spring/target/orders-spring-1.0.0.jar"

# 이름: (실행 명령, 준비됐는지 보는 파일)
STDIO = {
    "typescript": (["node", f"{ROOT}/typescript/src/server.ts"],
                   ROOT / "typescript/node_modules"),
    "java (옛 판)": ([*JAVA, "orders.OrdersServer"], ROOT / "java/target/lib"),
    "java (새 판)": ([*JAVA, "orders.OrdersServerModern"],
                   ROOT / "java/target/lib"),
    "csharp": (CSHARP, Path(CSHARP[1])),
}
SPRING = "spring"
SERVERS = [*STDIO, SPRING]

VECTORS = {
    "typescript": (["node", f"{ROOT}/typescript/src/vectors.ts"],
                   STDIO["typescript"][1]),
    "java": ([*JAVA, "orders.Vectors"], ROOT / "java/target/lib"),
    "csharp": ([*CSHARP, "vectors"], Path(CSHARP[1])),
}


def is_built(name: str) -> bool:
    return (SPRING_JAR if name == SPRING else STDIO[name][1]).exists()


@contextmanager
def server(
    name: str, orders: str, sdk_errors: bool = False,
    spring_protocol: str = "MODERN", spring_profile: str = "",
) -> Iterator[Server]:
    """서버에 붙을 때 쓸 것. sdk_errors면 SDK가 하는 대로 둔다."""
    env = {**os.environ, "ORDERS_FILE": orders}
    if sdk_errors:
        env["SDK_ERRORS"] = "1"
    if name != SPRING:
        command = STDIO[name][0]
        yield StdioServerParameters(
            command=command[0], args=command[1:], env=env)
        return
    with spring(env, f"--spring.ai.mcp.server.protocol={spring_protocol}",
                f"--spring.profiles.active={spring_profile}") as url:
        yield url


@contextmanager
def spring(env: dict[str, str], *args: str) -> Iterator[str]:
    """스프링 서버를 띄우고 주소를 준다."""
    port = free_port()
    process = subprocess.Popen(
        ["java", "-jar", str(SPRING_JAR), f"--server.port={port}",
         "--server.shutdown=immediate", *args],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for_slow(port, process)
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        process.terminate()
        process.wait(timeout=20)


def wait_for_slow(port: int, process: subprocess.Popen) -> None:
    """스프링은 켜지는 데 10초를 넘길 수 있어 세 번까지 기다린다."""
    for _ in range(2):
        try:
            return wait_for(port, process)
        except TimeoutError:
            pass
    wait_for(port, process)
