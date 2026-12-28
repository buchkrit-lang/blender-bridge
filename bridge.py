#!/usr/bin/env python3
"""BlenderBridge: tiny localhost service that runs Blender background jobs.

Security model:
- Binds to 127.0.0.1 only. Expose it solely through Tailscale Serve.
- Every request needs header X-Bridge-Token matching the token file.
- Jobs run inside ~/BlenderBridge/jobs/<job-id>/ only.
- No shell: Blender is exec'd directly with a fixed argument list.
- One job at a time, with a hard timeout.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path.home() / "BlenderBridge"
JOBS = ROOT / "jobs"
TOKEN_FILE = ROOT / ".token"
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
PORT = int(os.environ.get("BLENDER_BRIDGE_PORT", "3910"))
MAX_SCRIPT_BYTES = 2_000_000
MAX_TIMEOUT = 3600
JOB_LOCK = threading.Lock()
SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


def load_token() -> str:
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    if len(token) < 24:
        raise SystemExit("Token in ~/BlenderBridge/.token is too short (need 24+ chars).")
    return token


TOKEN = load_token()


def token_ok(header_value: str | None) -> bool:
    return bool(header_value) and hmac.compare_digest(header_value, TOKEN)


class Handler(BaseHTTPRequestHandler):
    server_version = "BlenderBridge/1.0"

    def log_message(self, fmt, *args):  # keep logs minimal, no headers/tokens
        print(f"{self.address_string()} {fmt % args}", flush=True)

    def reply(self, code: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            if not token_ok(self.headers.get("X-Bridge-Token")):
                return self.reply(401, {"ok": False, "error": "bad token"})
            version = subprocess.run(
                [BLENDER, "--version"], capture_output=True, text=True, timeout=30
            ).stdout.splitlines()[0]
            return self.reply(200, {"ok": True, "blender": version})
        return self.reply(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if self.path != "/jobs":
            return self.reply(404, {"ok": False, "error": "not found"})
        if not token_ok(self.headers.get("X-Bridge-Token")):
            return self.reply(401, {"ok": False, "error": "bad token"})
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_SCRIPT_BYTES * 2:
            return self.reply(413, {"ok": False, "error": "body too large"})
        try:
            req = json.loads(self.rfile.read(length))
            script = base64.b64decode(req["script_b64"], validate=True)
        except Exception:
            return self.reply(400, {"ok": False, "error": "bad request body"})
        if len(script) > MAX_SCRIPT_BYTES:
            return self.reply(413, {"ok": False, "error": "script too large"})
        name = req.get("name", "job")
        if not SAFE_NAME.match(name):
            return self.reply(400, {"ok": False, "error": "bad job name"})
        timeout = min(int(req.get("timeout_secs", 900)), MAX_TIMEOUT)
        blend_name = req.get("blend_file")  # optional, must already exist in jobs/_inputs
        blend_path = None
        if blend_name:
            if not SAFE_NAME.match(blend_name):
                return self.reply(400, {"ok": False, "error": "bad blend_file"})
            blend_path = JOBS / "_inputs" / blend_name
            if not blend_path.is_file():
                return self.reply(404, {"ok": False, "error": "blend_file not found"})

        if not JOB_LOCK.acquire(blocking=False):
            return self.reply(409, {"ok": False, "error": "another job is running"})
        try:
            job_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{name}-{uuid.uuid4().hex[:6]}"
            job_dir = JOBS / job_id
            (job_dir / "output").mkdir(parents=True)
            script_path = job_dir / "scene.py"
            script_path.write_bytes(script)
            cmd = [BLENDER, "--background"]
            if blend_path:
                cmd.append(str(blend_path))
            else:
                cmd.append("--factory-startup")
            cmd += ["--python-exit-code", "1", "--python", str(script_path),
                    "--", str(job_dir / "output")]
            started = time.time()
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True,
                                      timeout=timeout, cwd=job_dir)
                code, out, err = proc.returncode, proc.stdout, proc.stderr
            except subprocess.TimeoutExpired as exc:
                code, out, err = -1, exc.stdout or "", f"timeout after {timeout}s"
            (job_dir / "log.txt").write_text(out + "\n" + err, encoding="utf-8")
            outputs = []
            for path in sorted((job_dir / "output").rglob("*")):
                if path.is_file():
                    data = path.read_bytes()
                    outputs.append({
                        "name": str(path.relative_to(job_dir / "output")),
                        "bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(),
                        "b64": base64.b64encode(data).decode() if len(data) <= 20_000_000 else None,
                    })
            return self.reply(200, {
                "ok": code == 0,
                "job_id": job_id,
                "exit_code": code,
                "seconds": round(time.time() - started, 1),
                "log_tail": (out + err)[-4000:],
                "outputs": outputs,
            })
        finally:
            JOB_LOCK.release()


if __name__ == "__main__":
    JOBS.mkdir(parents=True, exist_ok=True)
    (JOBS / "_inputs").mkdir(exist_ok=True)
    print(f"BlenderBridge on 127.0.0.1:{PORT} (expose via Tailscale Serve only)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
