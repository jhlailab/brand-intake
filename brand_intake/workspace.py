"""Local web use cases. The existing engine owns all durable business and fact records."""
from __future__ import annotations

import hashlib
from pathlib import Path

from . import review
from .engine import Engine
from .export import export_profile
from .model_client import ModelError
from .schemas import Decision, Event, Profile

BASIC = {"area": "经营地区", "contact": "联系方式"}


class Stale(ValueError):
    pass


def version(p: Profile) -> str:
    return hashlib.sha256(p.model_dump_json().encode()).hexdigest()[:24]


def string(value, *, limit=240, optional=False):
    if value is None and optional:
        return ""
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise ValueError(f"请输入不超过 {limit} 个字的内容。")
    if not value.strip() and not optional:
        raise ValueError("请填写内容后再保存。")
    return value.strip()


def basic_items(p):
    return {key: next((f for f in reversed(p.facts) if f.scope == "brand"
                       and f.label == label and f.status == "confirmed"
                       and any(h.target == f.id and h.action == "basic" for h in p.history)), None)
            for key, label in BASIC.items()}


def pack(p):
    return {"profile": p.model_dump(mode="json"), "version": version(p),
            "basic": {k: f.id if f else None for k, f in basic_items(p).items()}}


def decide(p, action, key):
    review.decide(p, Decision(action=action, id=key))


def save_basic(p: Profile, data):
    if "name" in data:
        name = string(data["name"], optional=True) or None
        if p.brand.name != name:
            p.brand.name = name
            p.brand.public = False
            p.history.append(Event(action="brand", target=p.id, detail=name or ""))
    if "name_public" in data:
        allowed = bool(p.brand.name and data["name_public"] is True)
        if p.brand.public != allowed:
            p.brand.public = allowed
            p.history.append(Event(action="brand", target=p.id, detail="public" if allowed else "internal"))
    for key, old in basic_items(p).items():
        if key not in data:
            continue
        value = string(data[key], optional=True)
        if not value:
            if old:
                decide(p, "delete", old.id)
            continue
        if not old or old.value != value:
            review.manual_fact(p, old.id if old else None, scope="brand", label=BASIC[key], value=value)
            old = p.facts[-1]
            decide(p, "confirm", old.id)
            p.history.append(Event(action="basic", target=old.id))
            decide(p, "private", old.id)
        if key + "_public" in data:
            action = "public" if data[key + "_public"] is True else "private"
            if action != old.visibility or old.id in p.hold_ids:
                decide(p, action, old.id)


def save_fact(p, data):
    key = data.get("fact_id")
    old = review.find(p.entries, key) if key else None
    if old and any(v and v.id == key for v in basic_items(p).values()):
        raise ValueError("请通过基础信息编辑该条目。")
    scope = string(data.get("scope"))
    if scope != "brand":
        business = review.find(p.businesses, scope)
        if business.status == "pending":
            decide(p, "confirm", scope)
    review.manual_fact(p, key, scope=scope, label=string(data.get("label")),
                       value=string(data.get("value"), limit=4000),
                       kind=data.get("kind", "other"), qualifiers=data.get("qualifiers", {}))
    item = p.questions[-1] if data.get("kind") == "customer_question" else p.facts[-1]
    if data.get("confirm") is True:
        decide(p, "confirm", item.id)
        if data.get("public") is True:
            decide(p, "public", item.id)


class Workspace:
    def __init__(self, root: Path, client=None, mode="manual"):
        self.root, self.client, self.mode = root, client, mode

    def summary(self, e):
        rows, unreadable = [], 0
        for sid in e.list_sessions():
            try:
                p = e.get_profile(sid)
                stamp = e.store.path(sid).stat().st_mtime
            except (ValueError, OSError):
                unreadable += 1
                continue
            names = [b.name for b in p.businesses if b.status != "rejected"]
            rows.append({"id": p.id, "name": p.brand.name, "businesses": names, "updated": stamp,
                         "confirmed": sum(f.status == "confirmed" for f in p.entries),
                         "pending": sum(f.status == "pending" for f in p.entries)})
        return {"sessions": sorted(rows, key=lambda r: r["updated"], reverse=True), "unreadable": unreadable,
                "mode": self.mode, "model": self.client.model if self.client else None}

    def action(self, route, d):
        e = Engine(self.root, client=self.client)
        if route == "sessions":
            return self.summary(e)
        if route == "create":
            return pack(e.create_session())
        sid = d.get("id")
        if route == "open":
            try:
                return pack(e.resume(sid))
            except ValueError:
                if any(u.status == "processing" for u in e.get_profile(sid).inputs):
                    return {"busy": True}
                raise
        p = e.get_profile(sid)
        if version(p) != d.get("version"):
            raise Stale("此档案在其他窗口有改动。请刷新查看最新资料后再操作。")
        if route == "export":
            return export_profile(p, d.get("scope"), d.get("purpose", "public"))
        if route == "guide":
            if not self.client:
                raise ModelError("未启用模型，可直接手动编辑资料。")
            from .guidance import suggest
            scope = d.get("scope")
            if scope:
                review.check_scope(p, scope)
            skip = d.get("skipped", [])
            if not isinstance(skip, list):
                raise ValueError("无效的跳过记录。")
            prompt = suggest(self.client, p, scope=scope,
                             skipped=[string(s, limit=600) for s in skip[-12:]],
                             focus=string(d.get("focus"), limit=240, optional=True) or None)
            return {"guide": prompt}
        if route == "ingest":
            if not self.client:
                raise ModelError("未启用模型，可直接手动编辑资料。")
            text = string(d.get("text"), limit=2500)
            scope = d.get("scope") or None
            question = string(d.get("question"), optional=True) or None
            try:
                saved = e.ingest(sid, text, business_id=scope, question=question, expected=p)
                error = None
            except ValueError as exc:
                saved = e.get_profile(sid)
                if len(saved.inputs) == len(p.inputs) or saved.inputs[-1].text != text:
                    raise
                error = str(exc)
            return {**pack(saved), "error": error, "calls": e.call_log}
        if route == "review":
            ops = d.get("operations")
            if not isinstance(ops, list) or not ops or len(ops) > 500:
                raise ValueError("请先选择需要处理的资料。")
            return pack(e.review(sid, ops, expected=p))
        if route == "basic":
            return pack(e._user_action(sid, lambda x: save_basic(x, d), p))
        if route == "fact":
            return pack(e._user_action(sid, lambda x: save_fact(x, d), p))
        if route == "business":
            name = string(d.get("name"))
            return pack(e._user_action(sid, lambda x: review.business(x, name, d.get("business_id")), p))
        if route == "skip":
            return pack(e.skip(sid, expected=p))
        raise ValueError("找不到该操作。")
