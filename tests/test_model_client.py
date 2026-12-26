"""Offline wire-contract tests. No requests to external model providers."""

import json

import httpx
import pytest

from brand_intake.model_client import ModelClient, ModelError

BASE = "https://model.invalid/v1"
SECRET = "offline-placeholder"


@pytest.fixture
def clean_env(tmp_path, monkeypatch):
    for name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_TIMEOUT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_env_is_project_local_and_process_wins(clean_env, monkeypatch):
    (clean_env / ".env").write_text(
        f"LLM_BASE_URL={BASE}\nLLM_API_KEY={SECRET}\nLLM_MODEL=example\n",
        encoding="utf-8-sig",
    )
    child = clean_env / "isolated"
    child.mkdir()
    monkeypatch.chdir(child)
    with pytest.raises(ModelError, match="LLM_API_KEY"):
        ModelClient.from_env()
    monkeypatch.chdir(clean_env)
    monkeypatch.setenv("LLM_MODEL", "override")
    assert ModelClient.from_env().model == "override"
    monkeypatch.setenv("LLM_TIMEOUT", "not-a-number")
    with pytest.raises(ModelError, match="LLM_TIMEOUT"):
        ModelClient.from_env()


@pytest.mark.parametrize("url", [
    "http://model.invalid/v1", "https://user:test@model.invalid/",
    "https://model.invalid/?key=secret", "https://model.invalid/#/v1", "no-host",
])
def test_unsafe_config_is_rejected_locally(url):
    with pytest.raises(ModelError) as exc:
        ModelClient(url, SECRET, "example")
    assert url not in str(exc.value)


@pytest.mark.parametrize("url", [BASE, BASE + "/", BASE + "/chat/completions"])
def test_json_request_and_raw_response(url):
    requests = []

    def post(request):
        requests.append(request)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "  {broken "}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 6, "completion_tokens": 4,
                      "total_tokens": 10, "debug": "sensitive"},
            "model": "versioned",
        })

    client = ModelClient(url, SECRET, "example", transport=httpx.MockTransport(post))
    reply = client.complete("只给 JSON", "任意的商家原话")
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST" and str(request.url) == BASE + "/chat/completions"
    assert request.headers["Authorization"] == "Bearer " + SECRET
    assert json.loads(request.content) == {
        "model": "example", "stream": False, "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": "只给 JSON"},
                     {"role": "user", "content": "任意的商家原话"}],
    }
    assert reply.model == "versioned"
    assert reply.usage == {"prompt_tokens": 6, "completion_tokens": 4, "total_tokens": 10}
    assert reply.content == "  {broken "
    assert SECRET not in repr(client)


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.ConnectError])
def test_http_errors_are_single_attempt_and_redacted(error):
    calls = []

    def fail(request):
        calls.append(request)
        raise error(SECRET, request=request)

    client = ModelClient(BASE, SECRET, "example", transport=httpx.MockTransport(fail))
    with pytest.raises(ModelError) as exc:
        client.complete("JSON", "模拟原文")
    assert len(calls) == 1
    assert SECRET not in str(exc.value) and "模拟原文" not in str(exc.value)


@pytest.mark.parametrize("status", [301, 401, 429, 500])
def test_no_redirects_or_raw_error_bodies(status):
    calls = []

    def fail(request):
        calls.append(request)
        return httpx.Response(status, text=SECRET, headers={"Location": "https://other.invalid"})

    client = ModelClient(BASE, SECRET, "example", transport=httpx.MockTransport(fail))
    with pytest.raises(ModelError, match=str(status)) as exc:
        client.complete("JSON", "模拟原文")
    assert len(calls) == 1
    assert SECRET not in str(exc.value)


@pytest.mark.parametrize("body", ["bad JSON", "[]", "{}", '{"choices": []}'])
def test_invalid_http_envelope(body):
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=body))
    with pytest.raises(ModelError):
        ModelClient(BASE, SECRET, "example", transport=transport).complete("JSON", "测试")


@pytest.mark.parametrize(("text", "reason"), [(" ", "stop"), (None, "stop"), ("{}", "length")])
def test_empty_or_truncated_messages_report_available_usage(text, reason):
    response = {
        "choices": [{"message": {"content": text}, "finish_reason": reason}],
        "usage": {"total_tokens": 9},
    }
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=response))
    client = ModelClient("http://127.0.0.1:9000/v1", SECRET, "local", transport=transport)
    with pytest.raises(ModelError) as exc:
        client.complete("JSON", "测试")
    assert exc.value.usage == {"total_tokens": 9}
    assert exc.value.model == "local"
