"""Tiny HTTP front for runner.py. Each request runs in a fresh child process with OS
resource limits, so a runaway or malicious script cannot affect the next one.

POST /inspect {"file": "<name>"}            -> columns, dtypes, examples, preview
POST /run     {"file": "<name>", "code": ""} -> result of the code
POST /exec    {"code": ""}                   -> printed output of a chat code block (no file)
GET  /health

Only files directly inside DATA_DIR can be named (no paths). The container itself has no
network route out, a read-only filesystem and no Linux capabilities (see docker-compose.yml).
"""

import json
import os
import resource
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATA_DIR = os.getenv("DATA_DIR", "/data")
TIMEOUT_SECONDS = int(os.getenv("SANDBOX_TIMEOUT_SECONDS", "20"))
CPU_SECONDS = int(os.getenv("SANDBOX_CPU_SECONDS", "15"))
MEMORY_BYTES = int(os.getenv("SANDBOX_MEMORY_MB", "768")) * 1024 * 1024
MAX_BODY = 200_000
RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runner.py")


def limit_child() -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS))
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))      # cannot write files
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    resource.setrlimit(resource.RLIMIT_NPROC, (64, 64))    # no fork bombs
    os.setsid()


def resolve(name: str) -> str | None:
    if not name or os.path.basename(name) != name or name.startswith("."):
        return None
    path = os.path.join(DATA_DIR, name)
    return path if os.path.isfile(path) else None


def execute(job: dict) -> dict:
    try:
        completed = subprocess.run(
            [sys.executable, "-I", RUNNER], input=json.dumps(job), capture_output=True, text=True,
            timeout=TIMEOUT_SECONDS, preexec_fn=limit_child, env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "kind": "timeout", "error": f"The analysis took longer than {TIMEOUT_SECONDS} seconds."}
    if completed.returncode != 0 or not completed.stdout:
        reason = completed.stderr.strip().splitlines()[-1] if completed.stderr.strip() else f"exit code {completed.returncode}"
        if completed.returncode < 0 or "MemoryError" in reason:
            reason = "The analysis ran out of its memory or CPU allowance."
        return {"ok": False, "kind": "crash", "error": reason[:500]}
    return json.loads(completed.stdout)


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, {"status": "ok"})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_BODY or self.path not in ("/inspect", "/run", "/exec"):
            self._send(400, {"ok": False, "error": "bad request"})
            return
        try:
            request = json.loads(self.rfile.read(length))
        except ValueError:
            self._send(400, {"ok": False, "error": "invalid JSON"})
            return
        if self.path == "/exec":  # a code block from a chat answer: no spreadsheet
            self._send(200, execute({"action": "exec", "code": str(request.get("code", ""))}))
            return
        path = resolve(str(request.get("file", "")))
        if path is None:
            self._send(404, {"ok": False, "error": "file not found"})
            return
        job = {"action": self.path.strip("/"), "path": path, "code": str(request.get("code", ""))}
        self._send(200, execute(job))

    def log_message(self, fmt, *args):  # keep container logs short
        sys.stderr.write("sandbox: " + fmt % args + "\n")


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8100"))
    print(f"Sandbox listening on {port}, data in {DATA_DIR}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
