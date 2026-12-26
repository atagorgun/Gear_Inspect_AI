"""Mock AI servers for protocol contract tests. They follow the published request forms; they are not the
real services, so a passing test shows that the program speaks the protocol, not that a vendor accepts it."""

from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class MockServer:
    """``handler(path, headers, body) -> (status, payload | bytes, headers)``; every request is recorded."""

    def __init__(self, handler, *, tls=None):
        self.requests: list[dict] = []
        self.handler = handler
        self.delay = 0.0
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _answer(self, body):
                mock.requests.append({"method": self.command, "path": self.path, "body": body,
                                      "headers": {k.lower(): v for k, v in self.headers.items()}})
                if mock.delay:
                    time.sleep(mock.delay)
                status, payload, *more = mock.handler(self.path, mock.requests[-1]["headers"], body)
                data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
                headers = {"Content-Type": "application/json", **(more[0] if more else {})}
                try:
                    self.send_response(status)
                    for k, v in headers.items():
                        self.send_header(k, v)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:  # the client stopped waiting
                    pass

            def do_GET(self):
                self._answer(None)

            def do_POST(self):
                self._answer(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

            def do_CONNECT(self):  # a proxy: tunnel to the address given in ``mock.tunnel``
                mock.requests.append({"method": "CONNECT", "path": self.path, "body": None,
                                      "headers": {k.lower(): v for k, v in self.headers.items()}})
                if mock.tunnel is None:
                    self.send_response(407)
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                with socket.create_connection(mock.tunnel) as target:
                    def pump(a, b):
                        try:
                            while data := a.recv(65536):
                                b.sendall(data)
                        except OSError:
                            pass
                    back = threading.Thread(target=pump, args=(target, self.connection), daemon=True)
                    back.start()
                    pump(self.connection, target)

        self.tunnel = None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        if tls is not None:
            self.server.socket = tls.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    @property
    def posts(self):
        return [r for r in self.requests if r["method"] == "POST"]


def anthropic(answer, *, key="k-test-123456789", models=("model-a", "model-b"), stop="end_turn"):
    """POST /v1/messages and GET /v1/models; ``answer(body) -> dict or str``."""
    def handler(path, headers, body):
        if headers.get("x-api-key") != key:
            return 401, {"type": "error", "error": {"type": "authentication_error",
                                                    "message": f"invalid x-api-key {headers.get('x-api-key')}"}}
        if "anthropic-version" not in headers:
            return 400, {"type": "error", "error": {"message": "anthropic-version: header is required"}}
        if path == "/v1/models":
            return 200, {"data": [{"id": m, "display_name": m, "max_input_tokens": 200000, "max_tokens": 32000}
                                  for m in models]}
        if path != "/v1/messages":
            return 404, {"error": {"message": "not found"}}
        for refused in ("temperature", "top_p", "top_k"):
            if refused in body:
                return 400, {"error": {"message": f"{refused}: not supported"}}
        if body["model"] not in models:
            return 404, {"error": {"type": "not_found_error", "message": f"model: {body['model']}"}}
        text = answer(body)
        return 200, {"type": "message", "role": "assistant", "stop_reason": stop,
                     "content": [{"type": "thinking", "thinking": ""},
                                 {"type": "text", "text": text if isinstance(text, str) else json.dumps(text)}],
                     "usage": {"input_tokens": 120, "output_tokens": 30}}
    return handler


def openai_chat(answer, *, key="k-test-123456789", models=("model-a",), schema=True, limit="max_tokens"):
    """/v1/chat/completions, /v1/models and /v1/embeddings of an OpenAI-compatible server."""
    def handler(path, headers, body):
        if headers.get("authorization") != f"Bearer {key}" and key:
            return 401, {"error": {"message": "Incorrect API key provided"}}
        if path == "/v1/models":
            return 200, {"data": [{"id": m, "object": "model", "max_model_len": 16384} for m in models]}
        if path == "/v1/embeddings":
            return 200, {"data": [{"index": i, "embedding": [float(len(t)), 1.0]}
                                  for i, t in reversed(list(enumerate(body["input"])))]}
        if path != "/v1/chat/completions":
            return 404, {"error": {"message": "unknown path"}}
        if not schema and "response_format" in body:
            return 400, {"error": {"message": "response_format json_schema is not supported"}}
        if limit not in body:
            return 400, {"error": {"message": f"Unsupported parameter: 'max_tokens'. Use '{limit}' instead."}}
        text = answer(body)
        return 200, {"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": text if isinstance(text, str) else json.dumps(text)}}],
            "usage": {"prompt_tokens": 90, "completion_tokens": 12}}
    return handler


def openai_responses(answer, *, key="k-test-123456789"):
    def handler(path, headers, body):
        if headers.get("authorization") != f"Bearer {key}":
            return 401, {"error": {"message": "bad key"}}
        if path == "/v1/models":
            return 200, {"data": [{"id": "model-a"}]}
        if path != "/v1/responses":
            return 404, {"error": {"message": "unknown path"}}
        return 200, {"status": "completed", "output": [
            {"type": "reasoning", "summary": []},
            {"type": "message", "content": [{"type": "output_text", "text": json.dumps(answer(body))}]}],
            "usage": {"input_tokens": 50, "output_tokens": 9}}
    return handler


def ollama(answer):
    def handler(path, _headers, body):
        if path == "/api/tags":
            return 200, {"models": [{"name": "model-a", "size": 5, "digest": "d1"}]}
        if path == "/api/embed":
            return 200, {"embeddings": [[1.0, 0.0] for _ in body["input"]]}
        if path != "/api/chat":
            return 404, {"error": "not found"}
        return 200, {"message": {"content": json.dumps(answer(body))}, "done_reason": "stop",
                     "prompt_eval_count": 40, "eval_count": 8}
    return handler
