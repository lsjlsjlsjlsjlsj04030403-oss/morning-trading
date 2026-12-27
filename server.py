import json
import subprocess
import sys
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from news_signal import attach_news_signals
from flow_signal import attach_flow_signals

BASE_DIR = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8000


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        super().end_headers()

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/refresh":
            self.send_response(404)
            self.end_headers()
            return

        make_script = BASE_DIR / "make_site.py"
        if not make_script.exists():
            self._send_json(500, {"ok": False, "error": "make_site.py가 없습니다."})
            return

        try:
            proc = subprocess.run(
                [sys.executable, str(make_script)],
                cwd=str(BASE_DIR),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
            )
            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout or "make_site.py 실행 실패").strip()[-500:]
                self._send_json(500, {"ok": False, "error": err})
                return

            attach_news_signals(BASE_DIR)
            attach_flow_signals(BASE_DIR)
            self._send_json(200, {"ok": True})
        except Exception as e:
            self._send_json(500, {"ok": False, "error": str(e)})

    def _send_json(self, code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        super().log_message(fmt, *args)


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"http://{HOST}:{PORT} 실행 중 (종료: Ctrl+C)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n서버 종료")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
