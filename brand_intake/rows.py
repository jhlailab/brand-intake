"""Compact model response for services that struggle with a nested mutation protocol.

The model names the owner on each observation. The adapter produces ordinary
Delta operations, never confirmation, authorization or a direct profile mutation.
"""
import re
from typing import Literal

from pydantic import Field

from .schemas import CandidateBusiness, Delta, Kind, PendingChange, Qualifiers, Record, Short, Text
from .guards import MEASURE, requests_privacy


def _grounded_value(row, raw: str, unique: bool) -> str:
    """Use the whole short quantitative statement, including a trailing exception.

    The text is shown as a candidate. Do not substitute another numeric value,
    expand a mixed/private instruction, or take a span shared by several rows.
    """
    if (not unique or not raw or len(raw) > 80 or not MEASURE.search(raw)
            or requests_privacy(raw) or re.search(r"[；;。！？!?\n]", raw)):
        return row.value
    numbers = r"[±+-]?\d+(?:\.\d+)?%?"
    if set(re.findall(numbers, row.value)) - set(re.findall(numbers, raw)):
        return row.value
    quoted = re.sub(r"\s+", "", row.value) in re.sub(r"\s+", "", raw)
    quantified = re.search(r"\d|[一二三四五六七八九十]", row.value)
    restricted = re.search(r"[,，]\s*(?:不|没有)", raw)
    if quoted and (quantified or row.kind == "case"):
        return raw
    if restricted and row.kind in ("requirement", "case") and quantified:
        # Even if the model reordered the words, the endorsed text must keep
        # a negative condition attached to the same quantity.
        common = set(re.findall(r"\d+(?:\.\d+)?|[一二三四五六七八九十]+", row.value))
        if common and common.issubset(set(re.findall(r"\d+(?:\.\d+)?|[一二三四五六七八九十]+", raw))):
            return raw
    return row.value


class Row(Record):
    source: Short
    scope: Short | None
    label: Short
    value: Text
    kind: Kind = "other"
    qualifiers: Qualifiers = Field(default_factory=dict)
    replaces: Short | None = None
    issue: str | None = None
    ask: str | None = None
    private: bool = False


class Observations(Record):
    rows: list[Row] = Field(max_length=120)
    ask: str | None = None
    tips: list[Text] = Field(default_factory=list, max_length=3)
    resolved: list[Short] = Field(default_factory=list)
    withhold: list[Short] = Field(default_factory=list)
    control: Literal["skip", "stop"] | None = None

    def delta(self, spans=None) -> Delta:
        objects = {}
        facts = []
        spans = spans or {}
        ask = self.ask or next((row.ask for row in self.rows if row.ask), None)
        for row in self.rows:
            scope = row.scope
            raw = spans.get(row.source, "").strip("。，,；;！？!? \n")
            # Don't create a third business out of a trailing unassigned metric.
            # The model's own clarification can contradict its proposed owner.
            if (ask and len(objects) >= 2 and MEASURE.search(raw) and scope
                    and not re.fullmatch(r"B\d+", scope) and scope.removeprefix("+") not in raw
                    and (row.issue or row.source in ask or row.value in ask)):
                scope = None
                row.issue = ask
            # Preserve the exact short statement when a number was extracted
            # without its surrounding qualifiers. Never copy another row's text.
            unique = sum(r.source == row.source for r in self.rows) == 1
            value = _grounded_value(row, raw, unique)
            if scope and re.fullmatch(r"B\d+(?:\+B\d+)+", scope):
                row.issue = "一条资料指向多个业务，请分别核对适用范围"
                scope = None
            if scope in ("?", "null"):
                scope = None
            elif scope and (scope.startswith("+") or re.search(r"[\u4e00-\u9fff]", scope)):
                name = scope.removeprefix("+").strip()
                if name not in objects:
                    objects[name] = CandidateBusiness(name=name, ref=f"tmp{len(objects) + 1}", quote=row.source)
                scope = objects[name].ref
            elif scope not in ("brand", None) and not re.fullmatch(r"B\d+", scope):
                raise ValueError("scope 只能为已有 B 编号、新业务 +名称、brand 或 ?")
            facts.append(PendingChange(
                op="correct" if row.replaces else "add", target_id=row.replaces,
                scope=scope, label=row.label, value=value, qualifiers=row.qualifiers,
                kind=row.kind, quote=row.source, issue=row.issue or "", private=row.private))
        action = self.control or ("clarify" if ask else "suggest" if self.tips else "done")
        return Delta(business_candidates=list(objects.values()), fact_operations=facts,
                     clarifications=[ask] if ask else [], suggestions=self.tips,
                     next_action=action, resolve_ids=self.resolved, withhold_ids=self.withhold)
