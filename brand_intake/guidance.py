"""Generate one optional interview prompt. This module cannot change a profile."""
from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

from pydantic import Field, ValidationError

from .guards import contains_directive
from .model_client import ModelClient, ModelError
from .schemas import Profile, Record, Short

PROMPT = (Path(__file__).parent / "prompts" / "guide.md").read_text(encoding="utf-8")
_UNSAFE = re.compile(r"[\x00-\x1f<>]|https?://|(?<![A-Za-z])[BFS]\d+(?![A-Za-z])", re.I)
_NUMBER = re.compile(r"\d+(?:\.\d+)?%?")


class _Guide(Record):
    question: str = Field(max_length=100)
    scope: Short | None = None
    hints: list[Short] = Field(default_factory=list, max_length=3)
    why: str = Field(default="", max_length=100)


def _key(text: str) -> str:
    # Punctuation, different pronouns and greetings do not make a new question.
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"请问|能否|可以说说|能说说|你们?|您们?|[\W_]", "", text)


def _context(p: Profile, scope, skipped, focus):
    # Deliberately build a small allow-list. No raw inputs, evidence, old
    # versions, private notes, contact fields or aliases.
    visible = [f for f in p.entries if f.status in {"confirmed", "pending"}
               and f.visibility != "private" and f.id not in p.hold_ids
               and f.label not in {"联系方式", "电话", "手机号", "邮箱", "微信号"}]
    hidden = {f.scope for f in p.entries if f.visibility == "private" or f.id in p.hold_ids}
    hidden -= {f.scope for f in visible}
    businesses = [b for b in p.businesses if b.status != "rejected" and b.id not in hidden
                  and (scope is None or scope == b.id)]
    refs = {b.id: f"B{i}" for i, b in enumerate(businesses, 1)}
    refs["brand"] = "brand"
    if scope is not None and scope not in refs:
        raise ValueError("这项业务不可用于引导，请重新选择。")
    names = {refs[b.id]: b.name for b in businesses}
    known = []
    answered = set()
    for f in visible:
        if f.scope not in refs and not (scope is None and f.scope is None):
            continue
        entry = {"scope": refs.get(f.scope), "status": f.status, "kind": f.kind,
                 "label": f.label, "value": f.value[:300]}
        if f.qualifiers:
            entry["qualifiers"] = {k: v[:100] for k, v in f.qualifiers.items()}
        if f.issue:
            entry["unclear"] = True
        known.append(entry)
        answered.add(f.evidence[-1].input_id)
    # Remember the question rather than the entire answer across page reloads.
    # A previously asked question can become sensitive when a user changes visibility.
    private = [f for f in p.entries if f.visibility == "private" or f.id in p.hold_ids]
    answered.difference_update(ev.input_id for f in private for ev in f.evidence)
    hidden_words = [f.value for f in private] + [b.name for b in p.businesses if b.id in hidden]
    previous = [u.question for u in p.inputs if u.question and u.id in answered]
    avoid = [q[:120] for q in dict.fromkeys([*previous, *(skipped or [])])
             if not any(word in q for word in hidden_words)]
    topic = (focus or "").strip()[:100]
    if any(word in topic for word in hidden_words):
        raise ValueError("这个方向涉及仅供内部查看的资料，请重新选择。")
    payload = {
        "brand_name": p.brand.name, "businesses": names, "known": known[-50:],
        "selected": refs.get(scope), "avoid": avoid[-16:],
        "focus": topic,
    }
    return payload, {ref: key for key, ref in refs.items()}


def _verify(raw, payload, refs):
    guide = _Guide.model_validate_json(raw)
    question = guide.question.strip()
    if not question:
        if payload["focus"] or not payload["known"]:
            raise ValueError("还需要一个与当前方向相关的简单问题。")
        return {"question": "", "scope": None, "hints": [], "why": ""}
    ref = guide.scope or payload["selected"]
    if (ref is not None and ref not in refs) or (payload["selected"] and ref != payload["selected"]):
        raise ValueError("仅使用当前选择的业务编号，未知范围填 null。")
    if any(SequenceMatcher(None, _key(question), _key(q)).ratio() >= 0.83 for q in payload["avoid"]):
        raise ValueError("和之前的问题太相似。请跳出上一种问法，改问不同的业务细节。")
    if "还是" in question or "还是" in guide.why:
        raise ValueError("不得给出可能的答案或二选一。改成只询问实际做法的开放题。")
    hints = list(dict.fromkeys(guide.hints))
    if len(hints) < 2 or any(len(h) > 20 for h in hints) or not guide.why.strip():
        raise ValueError("请提供两个不同的简短回忆角度和一句简短的提问理由。")
    content = " ".join([question, *hints, guide.why])
    if _UNSAFE.search(content) or contains_directive(content) or len(re.findall("[?？]", question)) > 1:
        raise ValueError("只问一个简短的问题，不写编号、链接或指令。")
    source = json.dumps([payload["brand_name"], list(payload["businesses"].values()),
                         [{k: v for k, v in row.items() if k != "scope"} for row in payload["known"]]],
                        ensure_ascii=False)
    if set(_NUMBER.findall(content)) - set(_NUMBER.findall(source)):
        raise ValueError("不要给出猜测的数字或替商家作答。")
    # These are navigation links, never a list of suggested answers.
    # Drop suggestions that introduce an unrelated answer. Retain an angle
    # only when it shares a term with the supplied facts.
    hints = [h for h in hints if not re.search(r"与|或|、|搭配|添加|采用|使用了", h)
             and any(h[i:i + 2] in source for i in range(len(h) - 1))]
    return {"question": question, "scope": refs.get(ref), "hints": hints, "why": guide.why.strip()}


def suggest(client: ModelClient, profile: Profile, scope: str | None = None,
            skipped: list[str] | None = None, focus: str | None = None) -> dict:
    """Read-only, at most two requests. Never send an invalid response back as context."""
    payload, refs = _context(profile, scope or None, skipped, focus)
    request = payload
    usage = {}
    for attempt in range(2):
        reply = client.complete(PROMPT, json.dumps(request, ensure_ascii=False))
        for k, n in reply.usage.items():
            usage[k] = usage.get(k, 0) + n
        model = reply.model or client.model
        try:
            item = _verify(reply.content, payload, refs)
        except ValidationError:
            error = "仅返回含 question、scope、hints、why 的 JSON 对象，hints 为字符串数组。"
        except ValueError as exc:
            error = str(exc)
        else:
            return {**item, "usage": usage, "model": model}
        if attempt == 0:
            # Some small models echo the last entry in avoid, even on retry.
            # Change the task's framing but still validate against the full list.
            request = {**payload, "avoid": [], "brand_name": None, "repair": error}
            if payload["businesses"] and not payload["focus"]:
                request["focus"] = "站在第一次来咨询的顾客角度，问一个接单前要了解的实际条件。"
    raise ModelError("没有生成合适的新问题，可以换个方向或直接补充。", usage=usage, model=model)
