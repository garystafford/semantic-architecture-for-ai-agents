"""Serve only the credit demo and its read-only local analyst on loopback."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore

from demo.agent import answer, api_key, model
from esi.agent import LoopError, reasoning_effort

HOST = "127.0.0.1"
PORT = 8876
SLOT = BoundedSemaphore(1)


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, payload, mime="application/json"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return self.headers.get("Host") == f"{HOST}:{self.server.server_port}"

    def do_GET(self):
        if self.local() and self.path == "/api/status":
            return self.reply(
                200,
                {
                    "configured": bool(api_key()),
                    "model": model(),
                    "reasoning_effort": reasoning_effort(model()),
                },
            )
        if not self.local() or self.path not in ("/", "/index.html"):
            return self.reply(404, {"error": "Unknown page"})
        # The embedded page contains historical demo results and evaluation labels.
        page = "service.html" if "HARBOR_URL" in os.environ else "index.html"
        self.reply(200, Path(__file__).with_name(page).read_bytes(), "text/html")

    def do_POST(self):
        if (
            not self.local()
            or self.path != "/api/ask"
            or self.headers.get("Origin") != "http://" + self.headers["Host"]
        ):
            return self.reply(403, {"error": "Use the local agent page."})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "JSON required."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                raise ValueError()
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict) or set(payload) != {"question"}:
                raise ValueError()
        except (ValueError, TypeError):
            return self.reply(400, {"error": "Send one question."})
        question = payload["question"]
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 1200:
            return self.reply(
                400, {"error": "Enter a question of up to 1,200 characters."}
            )
        if not api_key():
            return self.reply(
                503, {"error": "Configure the server's OpenAI API key first."}
            )
        if not SLOT.acquire(blocking=False):
            return self.reply(
                429, {"error": "Another question is running. Try again shortly."}
            )
        try:
            self.stream(question.strip())
        except (BrokenPipeError, ConnectionResetError):
            return
        finally:
            SLOT.release()

    def stream(self, question):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store, no-transform")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        def publish(event):
            self.wfile.write((json.dumps(event) + "\n").encode())
            self.wfile.flush()

        try:
            answer(question, publish)
        except (BrokenPipeError, ConnectionResetError):
            raise
        except LoopError as exc:
            publish({"type": "error", "message": str(exc)})
        except (
            Exception
        ) as exc:  # noqa: BLE001 - never expose credentials or driver diagnostics
            self.log_error("Agent failed (%s)", type(exc).__name__)
            message = {
                401: "OpenAI could not authenticate the configured key.",
                403: "The configured OpenAI project lacks access. Check the model and project permissions.",
                404: "OpenAI returned 404. Check the model ID and project access.",
                429: "OpenAI rate or usage limit reached. Check quota before retrying.",
                400: "OpenAI rejected the request. Verify model support for Responses function calling.",
            }.get(
                getattr(exc, "status_code", None),
                "Unable to complete the OpenAI request. Check the server connection and API configuration.",
            )
            publish({"type": "error", "message": message})


if __name__ == "__main__":
    with ThreadingHTTPServer((HOST, PORT), Handler) as server:
        print(f"Open http://{HOST}:{PORT}/#agent", flush=True)
        server.serve_forever()
