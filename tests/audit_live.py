"""Re-check saved fictional runs without a model. Never score semantic truth from JSON validity."""
import argparse
import hashlib
import json
from pathlib import Path

from brand_intake.export import export_profile
from brand_intake.schemas import Profile


def check_run(directory: Path):
    fixtures = Path(__file__).parent / "fixtures" / "cases.json"
    cases = {case["id"]: case for case in json.loads(fixtures.read_text("utf-8"))}
    summary = json.loads((directory / "summary.json").read_text("utf-8"))
    assert summary["mode"] == "live"
    assert summary["prompt_sha256"] == hashlib.sha256((directory / "prompt.txt").read_bytes()).hexdigest()
    assert summary["fixture_sha256"] == hashlib.sha256(fixtures.read_bytes()).hexdigest()
    if "clarify_sha256" in summary:
        assert summary["clarify_sha256"] == hashlib.sha256((directory / "clarify.txt").read_bytes()).hexdigest()
    if "extra_sha256" in summary:
        extra = fixtures.with_name("extra.json")
        assert summary["extra_sha256"] == hashlib.sha256(extra.read_bytes()).hexdigest()
        case = json.loads(extra.read_text(encoding="utf-8"))
        cases[case["id"]] = case
    totals = summary["totals"]
    count = tokens = 0
    for key, meta in summary["cases"].items():
        assert meta["status"] == "completed", (key, meta)
        evidence = json.loads((directory / f"{key}.json").read_text(encoding="utf-8"))
        assert [t["input"] for t in evidence["turns"]] == cases[key]["turns"]
        assert evidence["checks"] == [dict(c, verdict="", note="") for c in cases[key]["checks"]]
        p = Profile.model_validate(evidence["final_internal"])
        assert p.id == evidence["session_id"]
        assert [i.text for i in p.inputs] == cases[key]["turns"]
        for t, u in zip(evidence["turns"], p.inputs):
            calls = t["calls"]
            count += len(calls)
            tokens += sum(c["usage"].get("total_tokens", 0) for c in calls)
            assert not t.get("error") and not t.get("review_error")
            assert len(calls) <= 2 and len(t["model_replies_raw"]) == sum(c["ok"] for c in calls)
            assert all(c["input_id"] == u.id for c in calls)
            assert u.status in ("stopped", "skipped") or (calls and calls[-1]["ok"])
            snapshot = t["state_after_input"]
            assert len(snapshot["clarifications"]) <= 1 and len(snapshot["suggestions"]) <= 3
            for row in snapshot["facts"] + snapshot["questions"]:
                if row["evidence"][-1]["input_id"] == u.id:
                    assert row["status"] != "confirmed" and row["visibility"] != "public"
        all_scopes = {b.id for b in p.businesses if b.status == "confirmed"}
        assert all_scopes == set(evidence["final_public_by_business"])
        outputs = [({"brand"}, evidence["final_public_brand_only"], None),
                   (all_scopes | {"brand"}, evidence["final_public_all"], "*")]
        outputs.extend(({"brand", k}, item["pack"], k)
                       for k, item in evidence["final_public_by_business"].items())
        for scopes, pack, arg in outputs:
            assert pack == export_profile(p, arg)
            records = pack["facts"] + pack["questions"]
            assert {r["id"] for r in records} == {
                f.id for f in p.entries if f.status == "confirmed" and f.visibility == "public"
                and not f.issue and f.scope in scopes and f.id not in p.hold_ids}
            assert {b["id"] for b in pack["businesses"]} == {r["scope"] for r in records} - {"brand"}
            for r in records:
                assert not {"evidence", "quote", "inputs", "history", "issue", "suggestions"} & r.keys()
                assert r["scope"] in scopes
                actions = {a.action for a in p.history if a.target == r["id"] and a.source == "user"}
                assert {"confirm", "public"} <= actions
        print(f"{key}  {len(p.inputs)} turns, {len(outputs)} public exports checked")
    assert count == totals["calls"] <= summary["max_calls"]
    assert tokens == totals["total_tokens"]
    print(f"OK  {count} calls, {tokens} reported tokens. Structural checks only.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("请勿关闭 Python 断言。")
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    check_run(parser.parse_args().directory)
