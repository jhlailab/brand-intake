"""Chat Completions JSON transport. Validation, retries and budgets live in the engine."""

import math
import os
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from dotenv import dotenv_values


class ModelError(RuntimeError):
    """Safe to display. Never expose a request, provider error body or secret here."""

    def __init__(self, message: str, *, usage: dict | None = None, model: str = ""):
        super().__init__(message)
        self.usage = usage or {}
        self.model = model


@dataclass(frozen=True)
class ModelReply:
    content: str = field(repr=False)
    usage: dict = field(default_factory=dict)
    model: str = ""


def _endpoint(base_url: str) -> str:
    try:
        url = httpx.URL(base_url.strip())
    except (httpx.InvalidURL, ValueError):
        raise ModelError("LLM_BASE_URL 无效。") from None
    local = url.host in {"localhost", "127.0.0.1", "::1"}
    if not url.host or url.username or url.password or "?" in base_url or "#" in base_url:
        raise ModelError("LLM_BASE_URL 需要主机名，不能含认证信息、查询或片段。")
    if url.scheme != "https" and not (local and url.scheme == "http"):
        raise ModelError("模型地址请使用 HTTPS，本机回环服务允许 HTTP。")
    base = str(url).rstrip("/")
    return base if base.endswith("/chat/completions") else base + "/chat/completions"


class ModelClient:
    def __init__(
        self, base_url: str, api_key: str, model: str, timeout: float = 90.0, *,
        transport: httpx.BaseTransport | None = None, response_protocol: str = "delta",
    ):
        self._endpoint = _endpoint(base_url)
        if not api_key or not api_key.isascii() or not api_key.isprintable() or " " in api_key:
            raise ModelError("LLM_API_KEY 为空或含无效字符。")
        if not model.strip() or not model.isprintable():
            raise ModelError("LLM_MODEL 为空或含无效字符。")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ModelError("LLM_TIMEOUT 必须是有限正数。")
        self._api_key = api_key
        self.model = model.strip()
        self._timeout = timeout
        self._transport = transport
        if response_protocol not in ("rows", "delta"):
            raise ModelError("LLM_PROTOCOL 支持 rows 或 delta。")
        self.response_protocol = response_protocol

    @classmethod
    def from_env(cls) -> "ModelClient":
        # Never let dotenv walk up to a different repository or interpolate unrelated secrets.
        path = Path.cwd() / ".env"
        try:
            file = dotenv_values(path, interpolate=False, encoding="utf-8-sig") if path.is_file() else {}
        except (OSError, UnicodeError):
            raise ModelError("无法读取项目 .env，请检查本机权限和 UTF-8 编码。") from None

        def value(key: str, default: str = "") -> str:
            return (os.environ.get(key, file.get(key, default)) or "").strip()

        names = ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL")
        missing = [key for key in names if not value(key)]
        if missing:
            raise ModelError("缺少模型配置 " + "、".join(missing) + "，请仅在本机配置。")
        try:
            timeout = float(value("LLM_TIMEOUT", "90"))
        except ValueError:
            raise ModelError("LLM_TIMEOUT 必须是秒数。") from None
        return cls(*(value(key) for key in names), timeout=timeout, response_protocol=value("LLM_PROTOCOL", "delta"))

    def complete(self, system: str, user: str) -> ModelReply:
        """Send exactly one non-streaming request, with no tools or redirects."""
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        try:
            # Local merchant records and the short-lived local key must stay on loopback.
            local = httpx.URL(self._endpoint).host in {"localhost", "127.0.0.1", "::1"}
            # Bound repetitive output from small local models on short web replies.
            if local and system.startswith("你整理商家自定义回答"):
                body["max_tokens"] = 160
            elif local and system.startswith("你是品牌访谈员"):
                body["max_tokens"] = 740
            elif local and system.startswith("<!-- prompt_version: interview-"):
                body["max_tokens"] = 340
            elif local and system.startswith("<!-- prompt_version: intake-"):
                body["max_tokens"] = 850
            with httpx.Client(timeout=self._timeout, follow_redirects=False,
                              trust_env=not local, transport=self._transport) as client:
                response = client.post(
                    self._endpoint,
                    headers={"Authorization": "Bearer " + self._api_key},
                    json=body,
                )
        except httpx.TimeoutException:
            raise ModelError("模型请求超时。") from None
        except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError):
            raise ModelError("模型接口连接失败，请检查模型地址和网络。") from None
        if not response.is_success:
            raise ModelError(f"模型接口返回 HTTP {response.status_code}。")
        try:
            data = response.json()
        except (ValueError, RecursionError):
            raise ModelError("模型接口响应不是有效的 JSON。") from None
        if not isinstance(data, dict):
            raise ModelError("模型接口返回了错误的响应结构。")

        # Do not forward provider-specific metadata, reasoning traces, or raw errors.
        raw_usage = data.get("usage")
        usage = {
            k: v for k, v in raw_usage.items()
            if k.endswith("_tokens") and type(v) is int and v >= 0
        } if isinstance(raw_usage, dict) else {}
        model = data.get("model")
        if not isinstance(model, str) or not model.strip() or not model.isprintable():
            model = self.model
        try:
            choice = data["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ModelError("模型接口缺少消息内容。", model=model, usage=usage) from None
        if choice.get("finish_reason") not in (None, "stop"):
            raise ModelError("模型输出被截断或未正常结束。", model=model, usage=usage)
        if not isinstance(content, str) or not content.strip():
            raise ModelError("模型返回了空内容。", model=model, usage=usage)
        # Keep the original text for evidence; an invalid *inner* JSON is the engine's job.
        return ModelReply(content=content, usage=usage, model=model)
