"""Live acceptance run against the configured model.

Only the merchant's words and the current profile are sent. The fixture's expected
results are written to the report for human review and never reach a request.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from .engine import CLARIFY_PROMPT, Engine, _references, _view, source_spans
from .guards import focus
from .model_client import ModelClient, ModelError
from .store import atomic_json

ROOT = Path(__file__).resolve().parent.parent
STATE = {"businesses", "facts", "questions", "clarifications", "suggestions", "notices", "stopped", "hold_ids"}


class Recorder:
    def __init__(self, inner):
        self.inner, self.replies = inner, []

    @property
    def model(self):
        return self.inner.model

    @property
    def response_protocol(self):
        return getattr(self.inner, "response_protocol", "delta")

    def complete(self, system, user):
        reply = self.inner.complete(system, user)
        self.replies.append(reply.content)
        return reply


def _snapshot(p) -> dict:
    data = p.model_dump(mode="json", include=STATE | {"inputs"})
    data["inputs"] = [{"id": i.id, "status": i.status, "error": i.error} for i in p.inputs]
    return data


def _scripted_review(engine: Engine, sid: str, p):
    """Stand in for a merchant who accepts every unambiguous candidate, then grants publication."""
    ops = [{"action": "confirm", "id": "all"}]
    # confirm all already includes ordinary items. Select only the revisions
    # and other individual decisions excluded by the bulk operation.
    ops += [{"action": "confirm", "id": f.id} for f in p.entries
            if f.status == "pending" and f.scope and not f.issue and (f.replaces or f.individual)]
    p = engine.review(sid, ops)
    grants = [{"action": "public", "id": f.id} for f in p.entries
              if f.status == "confirmed" and f.visibility == "unknown"]
    return engine.review(sid, grants), ops + grants


def run_case(case: dict, engine: Engine) -> dict:
    client = engine.client
    session = engine.create_session()
    sid = session.id
    turns = []
    for text in case["turns"]:
        replies, calls = len(client.replies), len(engine.call_log)
        entry = {"input": text}
        handles = _references(_view(engine.get_profile(sid)), None)
        entry["references"] = {ref: key for key, ref in handles.items()}
        entry["sources"] = source_spans(text)
        if engine.row_protocol:
            entry["focus"] = focus(text, _view(engine.get_profile(sid)))
        try:
            p = engine.ingest(sid, text)
        except ValueError as exc:
            entry["error"] = str(exc)
            p = engine.get_profile(sid)
        entry["model_replies_raw"] = client.replies[replies:]
        entry["calls"] = deepcopy(engine.call_log[calls:])
        entry["state_after_input"] = _snapshot(p)
        if "error" not in entry:
            try:
                p, ops = _scripted_review(engine, sid, p)
                entry["scripted_user_operations"] = ops
            except ValueError as exc:
                entry["review_error"] = str(exc)
                p = engine.get_profile(sid)
            entry["state_after_review"] = _snapshot(p)
        turns.append(entry)
        if "error" in entry or "review_error" in entry or p.stopped:
            break
    p = engine.get_profile(sid)
    businesses = [b.id for b in p.businesses if b.status == "confirmed"]
    all_public = engine.export_profile(sid, scope="*")
    names = {b["id"]: b["name"] for b in all_public["businesses"]}
    return {
        "case": case["id"], "title": case["title"], "session_id": sid,
        "turns": turns,
        "checks": [{**c, "verdict": "", "note": ""} for c in case["checks"]],
        "final_internal": engine.export_profile(sid, purpose="internal"),
        "final_public_all": all_public,
        "final_public_brand_only": engine.export_profile(sid),
        "final_public_by_business": {
            k: {"name": names.get(k), "pack": engine.export_profile(sid, scope=k)} for k in businesses
        },
    }


def _tokens(calls: list[dict]) -> int:
    return sum(c.get("usage", {}).get("total_tokens", 0) for c in calls)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="真实模型验收（会实际调用已配置的模型）")
    parser.add_argument("--live", action="store_true", help="确认产生真实模型调用")
    parser.add_argument("--cases", default="A,B,C,D", help="要运行的案例，逗号分隔")
    parser.add_argument("--max-calls", type=int, default=24, help="本次允许的最大模型请求次数")
    parser.add_argument("--data-dir", type=Path, default=Path("data/eval"))
    parser.add_argument("--output", type=Path, default=Path("outputs/acceptance"))
    args = parser.parse_args(argv)
    if not args.live:
        print("未指定 --live，未调用任何模型。离线回放请运行 python -m tests.test_scenarios。")
        return 2
    if args.max_calls < 1:
        print("调用上限必须大于零，已取消。", file=sys.stderr)
        return 2
    try:
        client = Recorder(ModelClient.from_env())
    except ModelError as exc:
        print(f"真实模型验收未运行：{exc}", file=sys.stderr)
        return 3
    engine = Engine(root=args.data_dir, client=client, max_calls=args.max_calls)
    prompt = engine.prompt
    version = re.search(r"prompt_version:\s*([\w.\-]+)", prompt)
    selected = [k.strip().upper() for k in args.cases.split(",") if k.strip()]
    fixtures = ROOT / "tests" / "fixtures"
    cases = json.loads((fixtures / "cases.json").read_text(encoding="utf-8"))
    extra = fixtures / "extra.json"
    if extra.is_file():
        cases.append(json.loads(extra.read_text(encoding="utf-8")))
    unknown = [k for k in selected if k not in {c["id"] for c in cases}]
    if not selected or unknown:
        print("没有这些案例：", "、".join(unknown), file=sys.stderr)
        return 2
    summary = {
        "protocol": client.response_protocol,
        "mode": "live", "started_at": datetime.now(timezone.utc).isoformat(),
        "model": client.model, "prompt_version": version.group(1) if version else "",
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "fixture_sha256": hashlib.sha256((ROOT / "tests" / "fixtures" / "cases.json").read_bytes()).hexdigest(),
        "max_calls": args.max_calls, "cases": {},
    }
    args.output.mkdir(parents=True, exist_ok=True)
    if extra.is_file() and cases[-1]["id"] in selected:
        summary["extra_sha256"] = hashlib.sha256(extra.read_bytes()).hexdigest()
    # Freeze the exact protocol that was actually sent, including its generated schema.
    if any((args.output / f"{k}.json").exists() for k in [*selected, "summary"]):
        print("输出目录已有验收记录，请用 --output 指定新目录。", file=sys.stderr)
        return 2
    (args.output / "prompt.txt").write_bytes(prompt.encode("utf-8"))
    if engine.row_protocol:
        (args.output / "clarify.txt").write_bytes(CLARIFY_PROMPT.encode("utf-8"))
        summary["clarify_sha256"] = hashlib.sha256(CLARIFY_PROMPT.encode("utf-8")).hexdigest()
    for case in cases:
        if case["id"] not in selected:
            continue
        result = run_case(case, engine)
        calls = [c for t in result["turns"] for c in t["calls"]]
        result["review_mode"] = "fictional_scripted_consent_not_human_validation"
        atomic_json(args.output / f"{case['id']}.json", result)
        incomplete = len(result["turns"]) != len(case["turns"]) or any(
            "error" in t or "review_error" in t for t in result["turns"]
        )
        summary["cases"][case["id"]] = {
            "status": "failed" if incomplete else "completed",
            "semantic_review": "pending",
            "turns_run": len(result["turns"]), "calls": len(calls),
            "retries": sum(1 for c in calls if c["attempt"] > 1),
            "total_tokens": _tokens(calls),
        }
        print(case["id"], summary["cases"][case["id"]], flush=True)
        if len(engine.call_log) >= args.max_calls:
            break
    for key in selected:
        summary["cases"].setdefault(key, {"status": "not_run_budget", "calls": 0})
    calls = engine.call_log
    summary["finished_at"] = datetime.now(timezone.utc).isoformat()
    summary["totals"] = {
        "calls": len(calls), "failed_calls": sum(1 for c in calls if not c["ok"]),
        "invalid_replies": sum(1 for c in calls if c.get("valid") is False),
        "total_tokens": _tokens(calls),
        "avg_latency_ms": round(sum(c["latency_ms"] for c in calls) / len(calls)) if calls else 0,
        "served_models": sorted({c["model"] for c in calls if c["model"]}),
    }
    atomic_json(args.output / "summary.json", summary)
    print(json.dumps(summary["totals"], ensure_ascii=False))
    print("completed 只表示调用和脚本复核完成，语义仍须人工逐项验收。")
    return 0 if all(c["status"] == "completed" for c in summary["cases"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
