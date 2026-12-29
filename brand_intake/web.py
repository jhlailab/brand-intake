"""Single-user local website with optional AMap JS API."""
from __future__ import annotations

import argparse
import json
import sys
import threading
import webbrowser
from contextlib import ExitStack
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import amap
from .local import local_model
from .model_client import ModelClient, ModelError
from .workspace import Workspace, Stale

STATIC = Path(__file__).parent / "static"
FILES = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
         "/assets.js": ("assets.js", "text/javascript"),
         "/app.js": ("app.js", "text/javascript"), "/storefront.svg": ("storefront.svg", "image/svg+xml"),
         "/logo.svg": ("logo.svg", "image/svg+xml")}


class LocalServer(ThreadingHTTPServer):
    # Windows SO_REUSEADDR can bind a second listener to the same live port.
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = False


def handler(workspace):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, status, payload, mime="application/json"):
            if isinstance(payload, dict):
                payload = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            policy = "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
            if mime == "text/html" and amap.js_key():
                domains = "https://*.amap.com https://*.autonavi.com https://*.is.autonavi.com"
                policy += (f"; script-src 'self' 'unsafe-eval' {domains}; connect-src 'self' {domains}; "
                           f"img-src 'self' data: blob: {domains}; style-src 'self' 'unsafe-inline' {domains}; "
                           "worker-src 'self' blob:")
            self.send_header("Content-Security-Policy", policy)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Brand-Intake", "web-v1")
            self.end_headers()
            self.wfile.write(payload)

        def allowed(self):
            host = self.headers.get("Host")
            port = self.server.server_port
            return (host in {f"127.0.0.1:{port}", f"localhost:{port}"}
                    and self.headers.get("Origin") in {None, "http://" + host}
                    and self.headers.get("Sec-Fetch-Site") not in {"cross-site", "same-site"})

        def do_GET(self):
            url = urlsplit(self.path)
            path = url.path
            if path.startswith("/_AMapService/"):
                if not self.allowed():
                    self.send(403, {"message": "请从本机网页操作。"})
                    return
                try:
                    status, body, mime = amap.proxy_js(path[len("/_AMapService/"):], url.query)
                except ValueError:
                    self.send(400, {"message": "地图服务请求无效或尚未配置。"})
                else:
                    self.send(status, body, mime)
                return
            port = self.server.server_port
            if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"} or path not in FILES:
                self.send(404, {"message": "没有该页面。"})
                return
            name, mime = FILES[path]
            try:
                self.send(200, (STATIC / name).read_bytes(), mime)
            except FileNotFoundError:
                self.send(404, {"message": "未找到网页资源。"})

        def do_POST(self):
            if (not self.allowed() or not self.path.startswith("/api/")
                    or self.headers.get_content_type() != "application/json"
                    or self.headers.get("X-Brand-Intake") != "1"):
                self.send(403, {"message": "请从本机网页操作。"})
                return
            try:
                size = int(self.headers.get("Content-Length", "-1"))
                if not 0 < size < 200000:
                    raise ValueError("请求长度超出范围。")
                payload = json.loads(self.rfile.read(size))
                if not isinstance(payload, dict):
                    raise ValueError("请求格式不正确。")
                result = workspace.action(self.path[5:], payload)
                self.send(200, result)
            except Stale as exc:
                self.send(409, {"message": str(exc)})
            except (ValueError, ModelError) as exc:
                self.send(400, {"message": str(exc)[:450]})
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            except (TypeError, KeyError, AttributeError, RecursionError):
                self.send(400, {"message": "参数无效，请检查后重试。"})
            except Exception:
                self.send(500, {"message": "处理未完成，请刷新查看已保存的档案。"})

    return Handler


def running(port):
    conn = HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        conn.request("GET", "/")
        return conn.getresponse().getheader("X-Brand-Intake") == "web-v1"
    except (OSError, OverflowError, HTTPException):
        return False
    finally:
        conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Brand Intake 本机网页")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path, default=Path("data/web"))
    parser.add_argument("--model-dir", type=Path, default=Path(".local-model"))
    parser.add_argument("--model", choices=["auto", "local", "api", "manual"], default="auto")
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--stop", action="store_true", help="关闭本目录启动的网页及其模型")
    args = parser.parse_args(argv)
    if args.stop:
        if not running(args.port) or not args.data_dir.is_dir():
            print("此端口未发现运行中的品牌资料网页。")
            return 1
        (args.data_dir / f".stop-{args.port}").touch()
        return 0
    if args.open and args.model == "auto" and running(args.port):
        webbrowser.open(f"http://127.0.0.1:{args.port}/")
        return 0
    model_dir = args.model_dir
    mode = args.model
    if mode == "auto":
        mode = "local" if any(model_dir.glob("*.gguf")) else "api"
    with ExitStack() as stack:
        try:
            workspace = Workspace(args.data_dir)
            server = stack.enter_context(LocalServer(("127.0.0.1", args.port), handler(workspace)))
            args.data_dir.mkdir(parents=True, exist_ok=True)
            signal = args.data_dir / f".stop-{server.server_port}"
            signal.unlink(missing_ok=True)
            if mode == "local":
                try:
                    stack.enter_context(local_model(model_dir))
                except (OSError, ValueError) as exc:
                    if args.model != "auto":
                        raise
                    print(f"本机模型不可用，进入手动填写：{exc}", file=sys.stderr)
                    mode = "manual"
            if mode != "manual":
                try:
                    workspace.client = ModelClient.from_env()
                except ModelError:
                    if args.model != "auto" or mode == "local":
                        raise
                    mode = "manual"
            workspace.mode = mode
            url = f"http://127.0.0.1:{server.server_port}/"
            print(f"品牌资料网页已启动  {url}  模式 {mode}  按 Ctrl+C 退出", flush=True)
            if args.open:
                threading.Timer(0.25, lambda: webbrowser.open(url)).start()
            # A double-clicked Windows shortcut may run without a console.
            # Only the owner of the local data directory can request a stop.
            server.timeout = 0.5
            while not signal.exists():
                server.handle_request()
            signal.unlink(missing_ok=True)
        except KeyboardInterrupt:
            return 0
        except (ModelError, ValueError, OSError, OverflowError) as exc:
            print(f"启动失败  {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
