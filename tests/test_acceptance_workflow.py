"""Offline regression tests of the acceptance runner, including its CLI.

Replace the client before configuration is read. All reports go to tmp_path,
never to the directory containing actual model runs.
"""
import json

import pytest

from brand_intake import eval as runner
from brand_intake.engine import Engine
from brand_intake.model_client import ModelClient, ModelReply


CHECK = "hidden-rubric-7ef2"
TITLE = "hidden-case-title-53a7"
FIRST = "接单需要预约。裱框 90 元，冲印 8 元。"
UPDATE = "裱框改为 96 元。冲印只收电子稿。"
REVOKE = "冲印的价格不要对外使用。"


def case(*turns, key="X"):
    return {
        "id": key, "title": TITLE, "turns": list(turns),
        "checks": [{"turn": 1, "critical": True, "expect": CHECK}],
    }


def fact(scope, label, value, **fields):
    return {"op": "add", "scope": scope, "label": label, "kind": "rule",
            "value": value, "quote": value, **fields}


INITIAL = {
    "business_candidates": [
        {"ref": "tmp1", "name": "裱框", "quote": "裱框 90 元"},
        {"ref": "tmp2", "name": "冲印", "quote": "冲印 8 元"},
    ],
    "fact_operations": [
        fact("brand", "接单", "需要预约"),
        fact("tmp1", "费用", "90 元"),
        fact("tmp2", "费用", "8 元"),
    ],
    "next_action": "done",
}


def correction(profile):
    old = next(f for f in profile["facts"] if f["value"] == "90 元")
    other = next(b for b in profile["businesses"] if b["name"] == "冲印")
    return {
        "fact_operations": [
            fact(old["scope"], "费用", "96 元", op="correct", target_id=old["id"]),
            fact(other["id"], "稿件", "只收电子稿"),
        ],
        "next_action": "done",
    }


def revoke(profile):
    old = next(f for f in profile["facts"] if f["value"] == "8 元")
    return {"withhold_ids": [old["id"]], "next_action": "done"}


class Offline:
    model = "offline-fixture"

    def __init__(self, *responses):
        self.responses = iter(responses)
        self.sent = []

    def complete(self, system, user):
        payload = json.loads(user)
        self.sent.append(payload)
        for marker in [CHECK, TITLE]:
            assert marker not in system + user
        assert "checks" not in payload and "expected" not in payload
        response = next(self.responses)
        if callable(response):
            response = response(payload["profile"])
        raw = response if isinstance(response, str) else json.dumps(response, ensure_ascii=False)
        return ModelReply(raw, usage={"total_tokens": 17}, model=self.model)


def values(pack):
    return {f["value"] for f in pack["facts"]}


def test_run_case_mixed_batch_and_correction_no_second_confirmation(tmp_path):
    model = Offline(INITIAL, correction, revoke)
    engine = Engine(tmp_path, runner.Recorder(model), max_calls=3)
    result = runner.run_case(case(FIRST, UPDATE, UPDATE, REVOKE), engine)
    assert [s["input"]["text"] for s in model.sent] == [FIRST, UPDATE, REVOKE]
    first, update, repeated, withdrawn = result["turns"]
    assert all("error" not in t and "review_error" not in t for t in result["turns"])
    assert not repeated["calls"] and not repeated["model_replies_raw"]
    assert [o["id"] for o in first["scripted_user_operations"] if o["action"] == "confirm"] == ["all"]
    assert all(f["visibility"] == "unknown" for f in first["state_after_input"]["facts"])
    before = {f["value"]: f for f in update["state_after_input"]["facts"]}
    assert before["90 元"]["status"] == "disputed"
    revision = before["96 元"]
    assert revision["replaces"] == before["90 元"]["id"]
    assert revision["status"] == "pending" and revision["visibility"] == "unknown"
    # Bulk confirmation includes the new unambiguous fact but skips revisions.
    confirmations = [o["id"] for o in update["scripted_user_operations"] if o["action"] == "confirm"]
    assert confirmations == ["all", revision["id"]]
    internal = result["final_internal"]
    history = [h["target"] for h in internal["history"] if h["action"] == "confirm"]
    assert all(history.count(f["id"]) == 1 for f in internal["facts"])
    assert next(f for f in internal["facts"] if f["value"] == "90 元")["status"] == "superseded"
    assert next(f for f in internal["facts"] if f["value"] == "8 元")["visibility"] == "private"
    assert not any(o["action"] == "public" for o in withdrawn["scripted_user_operations"])
    assert values(result["final_public_brand_only"]) == {"需要预约"}
    packs = {x["name"]: x["pack"] for x in result["final_public_by_business"].values()}
    assert values(packs["裱框"]) == {"需要预约", "96 元"}
    assert values(packs["冲印"]) == {"需要预约", "只收电子稿"}
    assert values(result["final_public_all"]) == {"需要预约", "96 元", "只收电子稿"}
    # Reopen the same archive and withdraw an existing grant without denying the fact.
    sid = result["session_id"]
    restored = engine.review(sid, [{"action": "unknown", "id": revision["id"]}])
    [record] = [f for f in restored.facts if f.id == revision["id"]]
    assert record.status == "confirmed" and record.visibility == "unknown"
    assert values(engine.export_profile(sid, record.scope)) == {"需要预约"}
    assert values(engine.export_profile(sid, "*")) == {"需要预约", "只收电子稿"}


@pytest.mark.parametrize("marked_private", [True, False])
def test_run_case_refusal_is_respected_even_if_model_misses_the_flag(tmp_path, marked_private):
    data = case("定制小样净价 19 元，内部参考，不要对外。", "请记下还需要预约。")
    reply = {
        "business_candidates": [{"ref": "tmp1", "name": "定制小样", "quote": "定制小样"}],
        "fact_operations": [fact("tmp1", "净价", "19 元", private=marked_private)],
        "next_action": "done",
    }
    client = Offline(reply, {"fact_operations": [fact("brand", "接单", "需要预约")], "next_action": "done"})
    result = runner.run_case(data, Engine(tmp_path, runner.Recorder(client)))
    assert len(result["turns"]) == 2
    assert all("error" not in t and "review_error" not in t for t in result["turns"])
    assert "19 元" not in json.dumps(client.sent[1], ensure_ascii=False)
    assert values(result["final_public_all"]) == {"需要预约"}
    assert "19 元" in json.dumps(result["final_internal"], ensure_ascii=False)
    for name, payload in result.items():
        if name.startswith("final_public"):
            text = json.dumps(payload, ensure_ascii=False)
            assert "19 元" not in text and "定制小样" not in text


def test_run_case_unknown_and_unresolved_stay_out_of_public_materials(tmp_path):
    reply = {"fact_operations": [fact(None, "周期", "约六天", issue="归属未说明")],
             "clarifications": ["这个周期具体指什么？"], "next_action": "clarify"}
    result = runner.run_case(case("约六天。"), Engine(tmp_path, runner.Recorder(Offline(reply))))
    [f] = result["final_internal"]["facts"]
    assert (f["status"], f["visibility"], f["scope"]) == ("pending", "unknown", None)
    assert not values(result["final_public_all"])
    assert result["turns"][0]["scripted_user_operations"] == [{"action": "confirm", "id": "all"}]


def test_unresolved_withdrawal_pauses_existing_grants_until_user_decides(tmp_path):
    # No valid ID was extracted, so it is unsafe to infer which previous fee can stay public.
    model = Offline(INITIAL, {"next_action": "done"})
    engine = Engine(tmp_path, runner.Recorder(model))
    result = runner.run_case(case(FIRST, "前面那项不要对外。", "停止", "这句话不应处理"), engine)
    assert len(model.sent) == 2 and len(result["turns"]) == 3
    assert result["final_internal"]["stopped"]
    assert not values(result["final_public_all"])
    assert not any(values(x["pack"]) for x in result["final_public_by_business"].values())
    assert {f["value"] for f in result["final_internal"]["facts"]} == {"需要预约", "90 元", "8 元"}
    assert result["turns"][-1]["calls"] == []


def invoke(monkeypatch, root, client, *args):
    # Separate the fictional acceptance script from the real A-D results.
    fixtures = root / "tests" / "fixtures"
    fixtures.mkdir(parents=True)
    cases = [case(FIRST, UPDATE), case(FIRST, key="Y")]
    (fixtures / "cases.json").write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(runner, "ROOT", root)
    monkeypatch.setattr(ModelClient, "from_env", classmethod(lambda cls: client))
    return runner.main(["--data-dir", str(root / "data"), "--output", str(root / "reports"), *args])


def read(root, report):
    return json.loads((root / "reports" / f"{report}.json").read_text("utf-8"))


def test_main_repairs_records_raw_attempts_and_leaves_review_pending(tmp_path, monkeypatch):
    model = Offline("bad json", INITIAL, correction)
    assert invoke(monkeypatch, tmp_path, model, "--live", "--cases", "X", "--max-calls", "3") == 0
    assert model.sent[1]["repair"]["previous_output"] == "bad json"
    assert UPDATE not in json.dumps(model.sent[0], ensure_ascii=False)
    summary, result = read(tmp_path, "summary"), read(tmp_path, "X")
    assert set(summary["cases"]) == {"X"}
    assert summary["cases"]["X"]["status"] == "completed"
    assert summary["cases"]["X"]["semantic_review"] == "pending"
    assert summary["cases"]["X"]["retries"] == 1
    assert summary["totals"]["calls"] == 3 and summary["totals"]["total_tokens"] == 51
    assert summary["model"] == model.model and summary["prompt_version"]
    assert result["checks"][0]["expect"] == CHECK and not result["checks"][0]["verdict"]
    assert result["turns"][0]["model_replies_raw"][0] == "bad json"
    assert [c["attempt"] for c in result["turns"][0]["calls"]] == [1, 2]
    assert values(result["final_public_all"]) == {"需要预约", "8 元", "96 元", "只收电子稿"}


@pytest.mark.parametrize("response", ["bad json", INITIAL], ids=["repair-blocked", "next-turn-blocked"])
def test_main_global_budget_blocks_requests_and_preserves_valid_results(tmp_path, monkeypatch, response):
    model = Offline(response)
    assert invoke(monkeypatch, tmp_path, model, "--live", "--cases", "X,Y", "--max-calls", "1") == 1
    summary, result = read(tmp_path, "summary"), read(tmp_path, "X")
    assert len(model.sent) == summary["totals"]["calls"] == 1
    assert summary["cases"]["X"]["status"] == "failed"
    assert summary["cases"]["Y"]["status"] == "not_run_budget"
    assert not (tmp_path / "reports" / "Y.json").exists()
    assert "上限" in result["turns"][-1]["error"]
    assert result["final_internal"]["inputs"][-1]["status"] == "failed"
    expected = set() if response == "bad json" else {"需要预约", "90 元", "8 元"}
    assert values(result["final_public_all"]) == expected


@pytest.mark.parametrize("args", [[], ["--live", "--max-calls", "0"], ["--live", "--cases", "Z"]])
def test_main_refuses_invalid_or_unapproved_runs(tmp_path, monkeypatch, args):
    model = Offline()
    assert invoke(monkeypatch, tmp_path, model, *args) == 2
    assert not model.sent and not (tmp_path / "reports").exists()
