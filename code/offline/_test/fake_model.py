"""사내 모델 서버를 대신하는 가짜 서버. 모델이 아니라 정해 둔 답을 준다."""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

MODEL = "qwen3.5:4b"
CALL = {
    "type": "function_call", "id": "fc_1", "call_id": "call_1",
    "name": "get_employee", "arguments": '{"employee_id": "E105"}',
    "status": "completed",
}
ANSWER = {
    "type": "message", "id": "msg_1", "role": "assistant",
    "status": "completed", "content": [{
        "type": "output_text", "annotations": [],
        "text": "가짜 서버가 정해 둔 답입니다.\n결론: 0일",
    }],
}


class Handler(BaseHTTPRequestHandler):
    def reply(self, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # /api/tags
        self.reply({"models": [{"name": MODEL}]})

    def do_POST(self) -> None:  # /v1/responses
        size = int(self.headers["Content-Length"])
        sent = json.loads(self.rfile.read(size))
        kinds = {item.get("type") for item in sent["input"]}
        item = ANSWER if "function_call_output" in kinds else CALL
        self.reply({
            "id": "resp_1", "object": "response", "created_at": 0,
            "model": MODEL, "status": "completed", "output": [item],
            "parallel_tool_calls": True, "tool_choice": "auto",
            "tools": [], "usage": {
                "input_tokens": 1, "output_tokens": 1, "total_tokens": 2,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens_details": {"reasoning_tokens": 0},
            },
        })


HTTPServer((sys.argv[1], 11434), Handler).serve_forever()
