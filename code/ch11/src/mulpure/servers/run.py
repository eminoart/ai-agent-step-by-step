"""같은 서버를 stdio나 로컬 HTTP로 띄운다."""

import argparse

from mcp.server import MCPServer


def run_server(mcp: MCPServer) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--http", type=int, metavar="PORT")
    port = parser.parse_args().http
    if port:
        # 내 컴퓨터 안에서만 열림. 인증은 7장에서 붙임
        mcp.run("streamable-http", host="127.0.0.1", port=port)
    else:
        mcp.run("stdio")
