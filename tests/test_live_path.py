"""The live path (ModelClient transport, engine, eval runner) exercised with local scripted responses only."""

import json

import httpx

from brand_intake import eval as live
from brand_intake.engine import PROMPT, Engine
from brand_intake.model_client import ModelClient, ModelReply

TEXT = "我们出租望远镜和三脚架。"
REPLY = {
    "business_candidates": [
        {"ref": "tmp1", "name": "望远镜", "type": "出租", "quote": "出租望远镜"},
        {"ref": "tmp2", "name": "三脚架", "type": "出租", "quote": "出租望远镜和三脚架"},
    ],
    "fact_operations": [],
    "resolve_ids": [], "withhold_ids": [], "clarifications": [], "suggestions": [],
    "next_action": "done",
}


def test_engine_through_model_client_transport(tmp_path):
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={
            "model": "scripted", "choices": [{"message": {"content": json.dumps(REPLY, ensure_ascii=False)},
                                                       "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 30, "total_tokens": 50},
        })

    client = ModelClient("https://model.invalid/v1", "offline-placeholder", "scripted",
                         transport=httpx.MockTransport(handler))
    e = Engine(root=tmp_path, client=client)
    p = e.create_session()
    p = e.ingest(p.id, TEXT)
    assert len(requests) == 1
    messages = requests[0]["messages"]
    assert messages[0]["content"] == PROMPT and messages[0]["role"] == "system"
    payload = json.loads(messages[1]["content"])
    assert payload["input"]["text"] == TEXT and payload["profile"]["facts"] == []
    assert [b.name for b in p.businesses] == ["望远镜", "三脚架"]
    assert all(b.status == "pending" for b in p.businesses)
    assert e.call_log == [{"input_id": p.inputs[0].id, "attempt": 1, "ok": True,
                           "usage": {"prompt_tokens": 20, "completion_tokens": 30, "total_tokens": 50},
                           "model": "scripted", "latency_ms": e.call_log[0]["latency_ms"]}]


def test_eval_runner_records_turns_reviews_and_exports_without_sending_checks(tmp_path):
    seen = []

    class Scripted:
        model = "offline-scripted"

        def complete(self, system, user):
            seen.append(system + user)
            return ModelReply(json.dumps(REPLY, ensure_ascii=False), usage={}, model=self.model)

    client = live.Recorder(Scripted())
    e = Engine(root=tmp_path, client=client, max_calls=2)
    case = {"id": "X", "title": "虚构案例", "turns": [TEXT], "checks": [{"turn": 1, "critical": True, "expect": "仅供人工核对的一句话"}]}
    result = live.run_case(case, e)
    assert "仅供人工核对的一句话" not in seen[0]
    # Two businesses are accepted by the batch confirmation; there is no fact to publish.
    assert result["turns"][0]["scripted_user_operations"] == [{"action": "confirm", "id": "all"}]
    assert all(b["status"] == "confirmed" for b in result["turns"][0]["state_after_review"]["businesses"])
    assert set(result["final_public_by_business"]) == {b["id"] for b in result["final_internal"]["businesses"]}
    assert result["checks"][0]["verdict"] == ""
    assert result["turns"][0]["model_replies_raw"] and result["turns"][0]["calls"][0]["ok"]
