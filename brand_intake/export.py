"""Publish by explicit scope allowlist. Only an internal review can see quotations."""
from .schemas import Fact, Profile
from .guards import requests_privacy


def export_profile(profile: Profile, scope=None, purpose="public") -> dict:
    if purpose == "internal":
        if scope is not None:
            raise ValueError("内部档案包含全部历史，不支持范围筛选")
        return profile.model_dump(mode="json")
    if purpose != "public":
        raise ValueError("未知导出用途")
    approved = {b.id: b.name for b in profile.businesses if b.status == "confirmed"}
    if scope == "*":
        scopes = set(approved)
    elif scope in (None, "brand"):
        scopes = set()
    elif isinstance(scope, str):
        scopes = {scope}
    elif isinstance(scope, (list, tuple)) and all(isinstance(s, str) for s in scope):
        scopes = set(scope)
    else:
        raise ValueError("范围应为已确认业务 ID 或 ID 列表")
    if not scopes <= approved.keys():
        raise ValueError("业务不存在或未确认")
    active = scopes | {"brand"}
    used = set()
    # A concurrent reader may observe a saved request while extraction is in flight.
    waiting = {u.business_id for u in profile.inputs if u.status == "processing" and requests_privacy(u.text)}

    def select(rows: list[Fact]) -> list[dict]:
        records = []
        for f in rows:
            if (f.status != "confirmed" or f.visibility != "public" or f.scope not in active
                    or f.issue or f.id in profile.hold_ids or None in waiting or f.scope in waiting):
                continue
            used.add(f.scope)
            row = f.model_dump(include={"id", "scope", "kind", "label", "value", "qualifiers", "revision"})
            row["business_name"] = approved.get(f.scope)
            row["source_ids"] = list(dict.fromkeys(e.input_id for e in f.evidence))
            records.append(row)
        return records

    facts, questions = select(profile.facts), select(profile.questions)
    return {
        "schema_version": profile.schema_version,
        "brand": {"id": profile.brand.id, "name": profile.brand.name if profile.brand.public else None},
        "businesses": [{"id": k, "name": v} for k, v in approved.items() if k in used],
        "facts": facts,
        "questions": questions,
    }
