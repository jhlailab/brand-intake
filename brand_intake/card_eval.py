"""Phase A: run the confirmation flow against a real model with scripted merchants.

The merchant simulator answers only from a fixed fact sheet. The model sees the
same request the web page would send; expectations are never sent to the model."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from . import cards
from .model_client import ModelClient, ModelError
from .nine import LABELS, compat, result

FIXTURES = Path(__file__).parent.parent / "tests" / "fixtures" / "card_cases.json"
_PUNCT = re.compile(r"[\s，。、；;：:！!？?“”\"'‘’（）()《》〈〉\-—…·,\.]")
PATIENCE = 2  # consecutive skips before a scripted merchant gives up answering


class Recorder:
    """Logs every real request and raw reply next to the state for later review."""

    def __init__(self, client):
        self.client, self.calls = client, []

    @property
    def model(self):
        return getattr(self.client, "model", "")

    def complete(self, system, user):
        record = {"request": json.loads(user), "at": time.time()}
        started = time.perf_counter()
        try:
            reply = self.client.complete(system, user)
        except ModelError as exc:
            record.update(ok=False, error=str(exc), latency_ms=round((time.perf_counter() - started) * 1000))
            self.calls.append(record)
            raise
        record.update(ok=True, raw=reply.content, usage=reply.usage, model=reply.model,
                      latency_ms=round((time.perf_counter() - started) * 1000))
        self.calls.append(record)
        return reply


def _grams(text: str) -> set[str]:
    s = _PUNCT.sub("", text)
    return {s[i:i + 2] for i in range(len(s) - 1)} or {s}


def _overlap(candidate: str, truth: str) -> float:
    c, t = _grams(candidate), _grams(truth)
    cn, tn = _PUNCT.sub("", candidate), _PUNCT.sub("", truth)
    if cn and (cn in tn or tn in cn):
        return 1.0
    return len(c & t) / max(1, len(c))


def verdict(value, truth: dict) -> str:
    """supported: the fact sheet backs this text; partial: related but adds words; unsupported: no basis."""
    items = [_PUNCT.sub("", t) for t in truth.get(value.field, [])]
    if value.applies_to and not any(value.applies_to in t for t in items):
        return "unsupported"
    best = max((_overlap(value.text, t) for t in items), default=0.0)
    return "supported" if best >= 0.5 else "partial" if best >= 0.3 else "unsupported"


def decide_all(state, case) -> list[dict]:
    """The scripted merchant confirms what the fact sheet supports and rejects the rest."""
    log = []
    for v in list(state.values):
        if v.status != "pending":
            continue
        mark = verdict(v, case["truth"])
        if mark == "supported" and not v.needs_scope:
            cards.confirm(state, v.id)
        else:
            cards.reject(state, v.id)
            if mark == "supported":
                mark = "partial"
        log.append({"id": v.id, "field": v.field, "text": v.text, "applies_to": v.applies_to,
                   "basis": v.basis, "verdict": mark})
    return log


def merchant(turn, case) -> tuple[list[str], str, bool]:
    used = case.setdefault("_used", [])
    haystack = turn.question + " " + " ".join(turn.choices)
    for i, line in enumerate(case["lines"]):
        if i not in used and any(k in haystack for k in line["match"]):
            used.append(i)
            picks = [c for c in turn.choices if any(p in c for p in line.get("pick", []))]
            return picks, line.get("text", ""), False
    truth = [_PUNCT.sub("", t) for t in case["truth"].get(turn.field, [])]
    picks = [c for c in turn.choices if any(c_n in t or t in c_n for t in truth for c_n in [_PUNCT.sub("", c)])]
    if picks:
        return picks, "", False
    return [], "", True


def run_case(case, client) -> dict:
    recorder = Recorder(client)
    started = time.perf_counter()
    state = cards.create(case["base"])
    decisions = decide_all(state, case)
    state = cards.advance(state, recorder)
    decisions += decide_all(state, case)
    skips = 0
    while not state.finished and state.open_turn is not None:
        turn = state.open_turn
        if len(state.turns) > cards.MAX_TURNS:
            break
        selected, text, skip = merchant(turn, case)
        if skip:
            skips += 1
            if skips >= PATIENCE:
                state.open_turn.skipped = True
                if turn.field and turn.field not in state.skipped:
                    state.skipped.append(turn.field)
                state = cards.finish(state)
                break
            state = cards.skip(state, recorder)
        else:
            skips = 0
            state = cards.answer(state, recorder, selected=selected, text=text)
        decisions += decide_all(state, case)
    decisions += decide_all(state, case)
    completed_by_model = state.finished and not state.error and skips < PATIENCE
    wall = round((time.perf_counter() - started) * 1000)
    answered = [t for t in state.turns if t.answered]
    for key in LABELS:
        if key in state.shared:
            state.shared.remove(key)
    metrics = {
        "turns": len([t for t in state.turns if t.question]),
        "answered": len(answered), "skipped": len([t for t in state.turns if t.skipped]),
        "typed_chars": sum(len(t.text) for t in answered), "clicks": sum(len(t.selected) for t in answered),
        "calls": len(recorder.calls), "repairs": sum(t.calls - 1 for t in state.turns if t.calls),
        "model_ms": sum(c["latency_ms"] for c in recorder.calls), "wall_ms": wall,
        "candidates": len(decisions),
        "confirmed": sum(d["verdict"] == "supported" for d in decisions),
        "partial": sum(d["verdict"] == "partial" for d in decisions),
        "unsupported": sum(d["verdict"] == "unsupported" for d in decisions),
    }
    return {"case": case["id"], "label": case["label"], "holdout": case.get("holdout", False),
            "completed_by_model": completed_by_model, "state": state.model_dump(mode="json"), "calls": recorder.calls, "decisions": decisions,
            "result": result(state), "export_shared": compat(state), "export_all_confirmed": compat(state, shared_only=False),
            "metrics": metrics}


def write_report(records: list[dict], model: str, out: Path) -> None:
    lines = [f"# 阶段 A 真实模型走查记录", "", f"模型：{model} · 样本 {len(records)} 组 · 记录目录 `{out.name}`", "",
             "商家回答只来自事先写好的事实清单；模型每轮只收到当轮已提交的信息。supported/partial/unsupported 是脚本按事实清单对每条模型候选的粗略判断，最终以人工逐条核对为准。", ""]
    lines.append("| 样本 | 问题数 | 跳过 | 打字 | 点选 | 调用 | 修复 | 模型耗时 s | 候选 | 有依据 | 部分 | 无依据 | 必填缺失 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in records:
        m = r["metrics"]
        lines.append(f"| {r['case']}{'（留出）' if r['holdout'] else ''} | {m['turns']} | {m['skipped']} | {m['typed_chars']} | {m['clicks']} | "
                     f"{m['calls']} | {m['repairs']} | {m['model_ms'] / 1000:.1f} | {m['candidates']} | {m['confirmed']} | "
                     f"{m['partial']} | {m['unsupported']} | {'、'.join(r['export_all_confirmed']['missing_required']) or '无'} |")
    for r in records:
        s = r["state"]
        lines += ["", f"## {r['case']} · {r['label']}", "", f"基础信息：{s['base']['name']} / {s['base']['industry']} / 地址已填（不发送给模型）", ""]
        for t in s["turns"]:
            if not t["question"] and not t["text"]:
                continue
            head = f"**第 {t['n']} 轮 · {LABELS.get(t['field'], t['field'] or '自由补充')}**" if t["question"] else f"**经营线索**"
            lines.append(head)
            if t["question"]:
                lines.append("")
                lines.append(f"问：{t['question']}")
                lines.append(f"选项（{'多选' if t['multiple'] else '单选'}，默认不选）：{'、'.join(t['choices']) or '无，商家自己填写'}")
                if t["why"]:
                    lines.append(f"提问理由（内部）：{t['why']}")
            if t["error"]:
                lines.append(f"模型错误：{t['error']}")
            for repair in t["repairs"]:
                lines.append(f"修复提示：{repair}")
            if t["skipped"]:
                lines.append("商家：跳过")
            else:
                if t["selected"]:
                    lines.append(f"商家点选：{'、'.join(t['selected'])}")
                if t["text"]:
                    lines.append(f"商家说：{t['text']}")
            for vid in t["candidates"]:
                v = next(x for x in s["values"] if x["id"] == vid)
                d = next((x for x in r["decisions"] if x["id"] == vid), {})
                lines.append(f"- 候选 [{d.get('verdict', '?')}] {LABELS[v['field']]}：{v['text']}"
                             + (f"（仅限 {v['applies_to']}）" if v["applies_to"] else "")
                             + f" ← 依据「{v['basis']}」")
            for note in t["notes"]:
                lines.append(f"- 程序：{note}")
            if t["latency_ms"]:
                lines.append(f"耗时 {t['latency_ms']} ms" + (f"，第 {t['calls']} 次调用才有效" if t["calls"] > 1 else ""))
            lines.append("")
        lines.append("最终九字段（已确认）：")
        lines.append("")
        lines.append("| 字段 | 内容 | 状态 |")
        lines.append("| --- | --- | --- |")
        for row in r["result"]["fields"]:
            lines.append(f"| {row['label']} | {row['text'] or '—'} | {row['status']} |")
        lines.append("")
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="九字段确认式填写：真实模型走查")
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--cases", default="", help="只跑指定样本，逗号分隔")
    parser.add_argument("--holdout", action="store_true", help="包含留出样本")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    cases = json.loads(FIXTURES.read_text(encoding="utf-8"))["cases"]
    wanted = {c.strip() for c in args.cases.split(",") if c.strip()}
    if wanted:
        cases = [c for c in cases if c["id"] in wanted]
    elif not args.holdout:
        cases = [c for c in cases if not c.get("holdout")]
    try:
        client = ModelClient.from_env()
    except ModelError as exc:
        print(f"真实模型验收受阻：{exc}", file=sys.stderr)
        return 2
    args.output.mkdir(parents=True, exist_ok=False)
    records = []
    for case in cases:
        print(f"运行 {case['id']} …", flush=True)
        record = run_case(case, client)
        records.append(record)
        (args.output / f"{case['id']}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    model = next((c["model"] for r in records for c in r["calls"] if c.get("model")), client.model)
    summary = {"model": model, "cases": [{k: r[k] for k in ("case", "label", "holdout", "metrics")} for r in records],
               "totals": {k: sum(r["metrics"][k] for r in records) for k in records[0]["metrics"]}}
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(records, model, args.output)
    print(json.dumps(summary["totals"], ensure_ascii=False))
    print(f"记录已保存到 {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
