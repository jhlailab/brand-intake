"""Optional launcher for a separately installed llama.cpp and a local GGUF model."""
from __future__ import annotations

import os
import secrets
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import httpx

from . import card_eval, cli, eval as evaluation


@contextmanager
def local_model(directory: Path):
    directory = directory.resolve()
    exe = directory / ("llama-server.exe" if os.name == "nt" else "llama-server")
    weights = list(directory.glob("*.gguf"))
    if not exe.is_file() or len(weights) != 1:
        raise ValueError("请在 .local-model 目录准备好 llama-server 和一个 GGUF 文件，详见 README。")
    model = weights[0].stem
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    token = secrets.token_hex(32)
    config = {"LLM_BASE_URL": url + "/v1", "LLM_API_KEY": token, "LLM_MODEL": model,
              "LLM_TIMEOUT": "180", "LLM_PROTOCOL": "rows"}
    original = {k: os.getenv(k) for k in config}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "LLAMA_"))}
    env["LLAMA_API_KEY"] = token
    cmd = [str(exe), "-m", weights[0].name, "--alias", model, "--host", "127.0.0.1",
           "--port", str(port), "--no-webui", "--no-slots", "--reasoning", "off",
           "--temp", "0", "--seed", "42", "-np", "1", "-c", "12288", "-n", "3072",
           "--no-context-shift", "--chat-template-kwargs", '{"enable_thinking":false}']
    layers = os.environ.get("BRAND_GPU_LAYERS")
    if layers is not None:
        if not layers.isdecimal():
            raise ValueError("BRAND_GPU_LAYERS 请填写非负整数或留空不设置。")
        cmd.extend(["-ngl", layers])
    print(f"正在启动本机模型 {model}，本次不使用云端配置。", flush=True)
    process = subprocess.Popen(cmd, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        deadline = time.monotonic() + 120
        with httpx.Client(base_url=url, timeout=2, trust_env=False) as check:
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise ValueError(f"本机模型启动失败，退出码 {process.returncode}。请检查运行库和模型文件。")
                try:
                    if check.get("/health").is_success:
                        if check.post("/v1/chat/completions", json={}).status_code != 401:
                            raise ValueError("模型端口缺少访问验证，已取消。")
                        reply = check.get("/v1/models", headers={"Authorization": "Bearer " + token})
                        if reply.is_success and any(m.get("id") == model for m in reply.json()["data"]):
                            break
                except httpx.TransportError:
                    pass
                time.sleep(0.4)
            else:
                raise ValueError("本机模型启动超时。请检查可用内存和模型文件。")
        os.environ.update(config)
        yield
    finally:
        for k, v in original.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    kind = args[0] if args and args[0] in ("eval", "cards") else ""
    live = bool(kind)
    if live:
        args.pop(0)
    run = {"eval": evaluation.main, "cards": card_eval.main}.get(kind, cli.main)
    if "--help" in args or "-h" in args or (live and "--live" not in args) or (not live and "--list" in args):
        return run(args)
    try:
        with local_model(Path(".local-model")):
            return run(args)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
