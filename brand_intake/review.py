"""User-only transitions. A model cannot confirm a candidate or grant publication."""
import json

from .schemas import Business, Decision, Event, Evidence, Fact, Profile, UserInput


def find(items, key):
    for item in items:
        if item.id == key:
            return item
    raise ValueError(f"找不到当前条目 {key}")


def manual(p: Profile, text: str) -> Evidence:
    u = UserInput(text=text, source="manual", status="applied")
    p.inputs.append(u)
    return Evidence(input_id=u.id, quote=text)


def check_scope(p: Profile, scope: str):
    if scope != "brand":
        if find(p.businesses, scope).status == "rejected":
            raise ValueError("该业务已拒绝")


def add_entry(p: Profile, f: Fact, source: str):
    (p.questions if f.kind == "customer_question" else p.facts).append(f)
    p.history.append(Event(action="propose", target=f.id, source=source, detail=f.replaces or ""))


def business(p: Profile, name: str, business_id: str | None = None):
    name = name.strip()
    if any(b.name == name and b.id != business_id and b.status != "rejected" for b in p.businesses):
        raise ValueError("已有同名业务，请使用其 ID，或加上能区分的名称")
    ev = manual(p, name)
    if business_id is None:
        b = Business(name=name, evidence=[ev], status="confirmed")
        p.businesses.append(b)
        p.history.append(Event(action="add_business", target=b.id, detail=ev.input_id))
        return
    b = find(p.businesses, business_id)
    if b.status == "rejected":
        raise ValueError("已拒绝的业务不可改名")
    old = b.name
    b.name = name
    b.evidence.append(ev)
    if old != name and old not in b.aliases:
        b.aliases.append(old)
    b.aliases = [a for a in b.aliases if a != name]
    # A public assertion includes its business name. A new name needs renewed consent.
    if old != name:
        for f in p.entries:
            if f.scope == b.id and f.visibility == "public":
                f.visibility = "unknown"
                p.history.append(Event(action="unknown", target=f.id, detail="业务更名，请重新授权"))
    p.history.append(Event(action="rename", target=b.id, detail=f"{old} → {name} ({ev.input_id})"))


def manual_fact(p: Profile, target_id=None, **changes):
    old = find(p.entries, target_id) if target_id else None
    if old and old.status not in ("confirmed", "pending", "disputed"):
        raise ValueError("只能修改当前资料")
    attrs = ("scope", "label", "value", "kind", "qualifiers")
    if not changes.keys() <= set(attrs) or all(v is None for v in changes.values()):
        raise ValueError("请只修改内容、限定条件、标签、类型或归属")
    if old and old.status == "disputed" and any(
        f.status == "pending" and has_ancestor(p, f, old.id) for f in p.entries
    ):
        raise ValueError("请编辑或拒绝已有修正候选，不能并行修改同一旧值")
    fields = {k: getattr(old, k) for k in attrs} if old else {}
    fields.update({k: v for k, v in changes.items() if v is not None})
    if fields.get("scope") is None:
        raise ValueError("请先指定归属")
    check_scope(p, fields["scope"])
    text = json.dumps(fields, ensure_ascii=False, sort_keys=True)
    evidence = manual(p, text)
    f = Fact(**fields, evidence=[*(old.evidence if old else []), evidence],
             visibility="private" if old and old.visibility == "private" else "unknown")
    if any(x.key() == f.key() and x.id != target_id and x.status in ("confirmed", "pending")
           for x in p.entries):
        raise ValueError("该业务已有相同资料")
    if old:
        if f.key() == old.key():
            raise ValueError("资料没有变化，请补充具体内容或限定条件。")
        if old.issue and (f.scope, f.value, f.qualifiers, f.kind) == (
                old.scope, old.value, old.qualifiers, old.kind):
            f.issue = old.issue
        old.status = "superseded" if old.status == "pending" else "disputed"
        f.replaces = old.id
        f.revision = old.revision + 1
        f.individual = True
        p.history.append(Event(action="edit", target=old.id, detail=f.id))
    add_entry(p, f, "user")
    if not any(x.status == "pending" and (x.issue or not x.scope) for x in p.entries):
        p.clarifications.clear()


def _confirm_fact(p: Profile, f: Fact):
    if f.status not in ("pending", "disputed") or f.issue or not f.scope:
        raise ValueError("存在歧义、缺少归属或状态不支持确认，请先编辑")
    if f.scope != "brand" and find(p.businesses, f.scope).status != "confirmed":
        raise ValueError("请先确认所属业务")
    if f.status == "disputed":
        if any(x.status == "pending" and has_ancestor(p, x, f.id) for x in p.entries):
            raise ValueError("请先解决相关修正候选")
        if f.visibility != "private":
            f.visibility = "unknown"
    parent = f.replaces
    while parent:
        old = find(p.entries, parent)
        if old.status == "confirmed":
            raise ValueError("原版已重新确认，请重新修改")
        if old.status in ("pending", "disputed"):
            old.status = "superseded"
            p.history.append(Event(action="supersede", target=old.id, detail=f.id))
        parent = old.replaces
    f.status = "confirmed"


def has_ancestor(p: Profile, f: Fact, key: str) -> bool:
    while f.replaces:
        if f.replaces == key:
            return True
        f = find(p.entries, f.replaces)
    return False


def decide(p: Profile, d: Decision):
    if d.id == "all":
        if d.action != "confirm":
            raise ValueError("仅支持批量确认，公开授权请明确指定条目")
        for b in p.businesses:
            if b.status == "pending":
                decide(p, Decision(action="confirm", id=b.id))
        for f in p.entries:
            if (f.status == "pending" and f.scope and not f.issue
                    and not f.replaces and not f.individual):
                decide(p, Decision(action="confirm", id=f.id))
        return
    item = find([*p.businesses, *p.entries], d.id)
    action = d.action
    if isinstance(item, Business):
        if item.status != "pending" or action not in ("confirm", "reject"):
            raise ValueError("业务候选仅可确认或拒绝；公开许可按事实设置")
        item.status = "confirmed" if action == "confirm" else "rejected"
        if action == "reject":
            for f in p.entries:
                if f.scope == item.id and f.status == "pending":
                    f.status = "rejected"
                    p.history.append(Event(action="reject", target=f.id, detail="所属业务被拒绝"))
    elif action == "confirm":
        _confirm_fact(p, item)
    elif action == "reject" and item.status == "pending":
        item.status = "rejected"
    elif action == "delete" and item.status in ("confirmed", "pending", "disputed"):
        item.status = "deleted"
        item.visibility = "private"
        for f in p.entries:
            if f.status == "pending" and has_ancestor(p, f, item.id):
                f.status = "rejected"
                p.history.append(Event(action="reject", target=f.id, detail="原资料已删除"))
    elif action in ("public", "private", "unknown") and (
        item.status == "confirmed" or (action == "private" and item.status == "pending")
    ):
        item.visibility = action
        if item.id in p.hold_ids:
            p.hold_ids.remove(item.id)
    else:
        raise ValueError("状态不允许此操作；请先确认事实，再单独设置对外许可")
    if action in ("reject", "delete") and not any(
            x.status == "pending" and (x.issue or not x.scope) for x in p.entries):
        p.clarifications.clear()
    p.history.append(Event(action=action, target=item.id))
