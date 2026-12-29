"""Recheck the captured fictional runs offline. No model calls or merchant data access."""
import json
from pathlib import Path
from statistics import median


def load(name):
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8-sig"))


records = load("traces.json")
assert not records["leaks"]
requests = 0
first = []
for case in records["cases"]:
    events = case["v2"]["events"]
    assert events[2]["a"] == "interview" and events[2]["guide"]["question"]
    expected = events[1]["input"]["industry"].split(" / ")[-1]
    assert events[2]["models"][0]["request"] == {"industry": expected}
    first.append(events[2]["ms"])
    calls = [m["request"] for e in events for m in e["models"]]
    requests += len(calls)
    assert events[-1]["a"] == "export"
    package = events[-1]["pack"]
    combined = json.dumps([calls, package], ensure_ascii=False)
    assert not any(marker in combined for marker in ("样本街", "保密联络"))
    rows = events[-2]["rows"]
    for f in package["facts"] + package["questions"]:
        assert f["source_ids"] and any(
            row["owner"] == (f["business_name"] or "brand")
            and (row["label"], row["value"], row["kind"]) == (f["label"], f["value"], f["kind"])
            and row["state"] == "confirmed" and row["privacy"] == "public"
            and not row["issue"] and row["source"] for row in rows
        ), (case["scenario"], f)
print(f"{len(first)} V2 runs, {requests} model requests, only industry in first request")
print("Public rows match final review snapshots. No private test markers in requests or public packages.")
print(f"First question in ms: min {min(first)}, median {median(first)}, max {max(first)}")
same = [c for c in records["cases"] if c["comparison"] == "同输入"]
slower = sum(c["v2"]["metrics"]["apiMs"] > c["control"]["metrics"]["apiMs"] for c in same)
print(f"Longer cumulative request time for V2 in {slower}/{len(same)} same-input pairs")
download = load("browser-pack.json")
assert [b["name"] for b in download["businesses"]] == ["餐桌"]
assert any("长宽" in f["value"] for f in download["facts"])
assert not any(t in str(download) for t in ["座高", "美式", "欧式", "样本街", "保密联络"])
assert not load("browser-rec.json")["errors"] and not load("manual-rec.json")["errors"]
print("Browser download checked. Semantic correctness still needs human review.")
