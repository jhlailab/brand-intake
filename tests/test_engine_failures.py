"""Engine failure and boundary paths. Replies are scripted; no request leaves the process."""

import json

import pytest

from brand_intake.engine import BudgetReached, Engine, locate
from brand_intake.model_client import ModelError, ModelReply

TEXT = "周六需要提前一天预约。"
ADD = {
    "op": "add", "target_id": None, "scope": "brand", "label": "预约",
    "value": "周六需要提前一天预约", "qualifiers": {}, "kind": "rule",
    "quote": "周六需要提前一天预约。", "issue": "", "private": False,
}
GOOD = {"fact_operations": [ADD], "next_action": "done"}


class Replies:
    model = "offline-scripted"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls, self.payloads = 0, []

    def complete(self, system, user):
        self.calls += 1
        self.payloads.append(json.loads(user))
        reply = self.replies[min(self.calls - 1, len(self.replies) - 1)]
        if isinstance(reply, Exception):
            raise reply
        return ModelReply(reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False), model=self.model)


def test_invalid_json_gets_one_repair_with_the_error_and_keeps_the_input(tmp_path):
    client = Replies("这不是 JSON", GOOD)
    e = Engine(root=tmp_path, client=client)
    p = e.create_session()
    p = e.ingest(p.id, TEXT)
    assert client.calls == 2
    repair = client.payloads[1]["repair"]
    assert "JSON" in repair["error"] and repair["previous_output"] == "这不是 JSON"
    assert client.payloads[1]["input"]["text"] == TEXT
    assert [f.value for f in p.facts] == ["周六需要提前一天预约"]
    assert p.facts[0].status == "pending" and p.facts[0].visibility == "unknown"
    assert p.inputs[0].status == "applied"


def test_unlocatable_evidence_fails_twice_without_writing_and_can_be_retried(tmp_path):
    bad = {"fact_operations": [dict(ADD, quote="周日也营业")], "next_action": "done"}
    client = Replies(bad, bad)
    e = Engine(root=tmp_path, client=client)
    p = e.create_session()
    sid = p.id
    with pytest.raises(ValueError, match="未写入"):
        e.ingest(sid, TEXT)
    p = e.get_profile(sid)
    assert p.facts == [] and p.inputs[0].status == "failed"
    assert "周日也营业" in p.inputs[0].error and client.calls == 2
    assert "周日也营业" in client.payloads[1]["repair"]["error"]
    e.client = Replies(GOOD)
    p = e.retry(sid, p.inputs[0].id)
    assert [f.value for f in p.facts] == ["周六需要提前一天预约"]
    assert len(p.inputs) == 1 and p.inputs[0].status == "applied"


def test_unknown_ids_and_forged_fields_are_rejected_before_any_write(tmp_path):
    wrong_target = {"fact_operations": [dict(ADD, op="correct", target_id="f_missing")], "next_action": "done"}
    wrong_scope = {"fact_operations": [dict(ADD, scope="b_0000000000000000")], "next_action": "done"}
    forged = {"fact_operations": [dict(ADD, status="confirmed", visibility="public")], "next_action": "done"}
    for reply in (wrong_target, wrong_scope, forged):
        e = Engine(root=tmp_path, client=Replies(reply))
        p = e.create_session()
        with pytest.raises(ValueError):
            e.ingest(p.id, TEXT)
        after = e.get_profile(p.id)
        assert after.facts == [] and after.inputs[0].status == "failed"


def test_transport_failure_keeps_the_last_profile_and_hides_provider_details(tmp_path):
    e = Engine(root=tmp_path, client=Replies(ModelError("模型接口返回 HTTP 401。")))
    p = e.create_session()
    e.review(p.id, [{"action": "confirm", "id": "all"}])
    before = e.get_profile(p.id).model_dump()
    with pytest.raises(ValueError, match="HTTP 401") as exc:
        e.ingest(p.id, TEXT)
    assert len(str(exc.value)) < 200
    after = e.get_profile(p.id)
    assert after.facts == before["facts"] and after.inputs[0].status == "failed"
    assert len(e.call_log) == 2 and all(not c["ok"] for c in e.call_log)


def test_repeated_input_adds_no_duplicate_fact_or_business(tmp_path):
    reply = {"business_candidates": [{"ref": "tmp1", "name": "预约", "quote": TEXT}],
             "fact_operations": [dict(ADD, scope="tmp1")], "next_action": "done"}
    e = Engine(root=tmp_path, client=Replies(reply))
    p = e.create_session()
    e.ingest(p.id, TEXT)
    e.review(p.id, [{"action": "confirm", "id": "all"}])
    p = e.ingest(p.id, TEXT)
    assert len(p.businesses) == 1 and len(p.facts) == 1 and len(p.inputs) == 2
    assert p.facts[0].status == "confirmed" and p.notices


def test_scope_by_exact_business_name_is_mapped_but_ambiguous_names_are_rejected(tmp_path):
    e = Engine(root=tmp_path, client=Replies({"fact_operations": [dict(ADD, scope="预约咨询")], "next_action": "done"}))
    p = e.create_session()
    p = e.add_business(p.id, "预约咨询")
    e.rename_business(p.id, p.businesses[0].id, "预约")
    p = e.ingest(p.id, TEXT)
    assert p.facts[0].scope == p.businesses[0].id
    e.add_business(p.id, "预约咨询")
    with pytest.raises(ValueError):
        e.ingest(p.id, TEXT)


def test_call_budget_stops_spend_and_records_the_unprocessed_input(tmp_path):
    e = Engine(root=tmp_path, client=Replies(GOOD), max_calls=1)
    p = e.create_session()
    e.ingest(p.id, TEXT)
    with pytest.raises(BudgetReached):
        e.ingest(p.id, "节假日照常营业。")
    p = e.get_profile(p.id)
    assert len(p.inputs) == 2 and p.inputs[1].status == "failed"
    assert len(e.call_log) == 1 and len(p.facts) == 1


def test_stop_then_resume_keeps_confirmed_data_and_export(tmp_path):
    e = Engine(root=tmp_path, client=Replies(GOOD, {"next_action": "stop"}))
    p = e.create_session()
    p = e.ingest(p.id, TEXT)
    e.review(p.id, [{"action": "confirm", "id": p.facts[0].id}, {"action": "public", "id": p.facts[0].id}])
    before = e.export_profile(p.id)
    p = e.ingest(p.id, "就这些了。")
    assert p.stopped and e.get_profile(p.id).stopped
    assert e.export_profile(p.id) == before
    p = e.resume(p.id)
    assert not p.stopped and e.export_profile(p.id) == before


def test_locate_tolerates_only_whitespace_differences():
    assert locate("周六需要  提前一天预约。", "周六需要 提前一天预约。") == "周六需要  提前一天预约。"
    with pytest.raises(ValueError):
        locate("周六需要提前一天预约。", "周日")
