"""One merchant-facing question. This read-only skill never commits suggestions as facts."""
from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from pathlib import Path

from pydantic import Field, ValidationError

from .guards import PICK_SCOPE, contains_directive, requests_privacy
from .guidance import _key, _NUMBER, _UNSAFE
from .model_client import ModelClient
from .schemas import Profile, Record, Short

PROMPT = (Path(__file__).parent / "prompts" / "interview.md").read_text(encoding="utf-8")
OPENING = (Path(__file__).parent / "prompts" / "opening.md").read_text(encoding="utf-8")
DETAIL = (Path(__file__).parent / "prompts" / "detail.md").read_text(encoding="utf-8")
VARIANT = (Path(__file__).parent / "prompts" / "variant.md").read_text(encoding="utf-8")
_SENSITIVE = re.compile(r"联系方式|联络方式|联系电话|电话|手机号码?|微信号?|邮箱|地址|门牌|经纬度|身份证|"
                        r"\d{8,}|[\w.+-]+@[\w.-]+|(?:街道|路|巷|街)\s*\d+\s*号")
_RISK = re.compile(r"胜率|成功率|通过率|百分之|保证|承诺|包获|获奖|荣誉|资质|证书|排名|第一名|最优|百分百|[%％]")
_SCOPE = re.compile(r"归属|范围待|适用(?:范围|对象)|对应哪|哪(?:个|些|项).*业务|指向不明")
_PART = re.compile(r"(?:有的|有些|部分|个别|有几种|仅限|只有|少数)[^，。；！？\n]{0,15}(?:可以|能|可|支持|提供|允许|接受)[^，。；！？\n]{1,24}")
_SPLIT = re.compile(r"分工|各管|各负责|专人负责|各自负责|分别负责|分管")
_GENERIC = re.compile(r"^(?:我们|本店|主要|主营|提供|有|做|卖|经营|承接|出售|销售|服务|产品|业务|是|做的|的|[、，。,.和及与\s])*$")


def explicit_variants(text):
    """Read only a short, positive enumeration. Never build the product of two lists."""
    if re.search(r"不|无|没|除|仅|只|或|可能|未定|暂", text):
        return []
    body = re.sub(r"^(?:也有|还有|可选|分为|有分|有)", "", text).removesuffix("的")
    parts = list(dict.fromkeys(v.strip() for v in re.split("[、和及与]", body)))
    if not 2 <= len(parts) <= 6 or any(not 1 < len(v) <= 12 or not _safe(v)
                                        or _RISK.search(v) or _NUMBER.search(v) for v in parts):
        return []
    return parts


class _Draft(Record):
    question: str = Field(max_length=100)
    scope: Short | None = None
    choices: list[Short] = Field(default_factory=list, max_length=12)
    multiple: bool = True
    purpose: str = Field(default="", max_length=30)
    why: str = Field(default="", max_length=120)


def _safe(s):
    return not (_SENSITIVE.search(s) or _UNSAFE.search(s) or contains_directive(s) or requests_privacy(s))


def _plan(profile, focus):
    # No brand name, private field, address, question history, evidence or raw
    # transcript is passed to the model. Look only at current displayable rows.
    basic = {h.target for h in profile.history if h.action == "basic"}
    private = [f for f in profile.entries if f.visibility == "private" or f.id in profile.hold_ids]
    hidden = {f.value for f in private} | {v for f in private for v in f.qualifiers.values()}
    industry = next((f.value for f in profile.entries if f.id in basic and f.label == "所属行业"
                     and f.status == "confirmed" and f not in private and _safe(f.value)
                     and not any(secret in f.value for secret in hidden)), "")
    active = [f for f in profile.entries if f.status in ("pending", "confirmed")
              and f.id not in basic and f not in private and _safe(f.label + f.value)
              and not any(secret in f.label + f.value for secret in hidden)]
    unavailable = {f.scope for f in profile.entries if f not in active} - {f.scope for f in active}
    businesses = [b for b in profile.businesses if b.status != "rejected" and b.id not in unavailable
                  and _safe(b.name) and not any(secret in b.name for secret in hidden)]
    refs = {f"B{i}": b.id for i, b in enumerate(businesses, 1)}
    names = {k: b.name for k, b in zip(refs, businesses)}
    index = {v: k for k, v in refs.items()}
    active = [f for f in active if f.scope in index or f.scope in (None, "brand")]
    if profile.businesses and not businesses:
        return None
    if focus:
        focus = names.get(index.get(focus), focus)
        if not _safe(focus) or any(w in focus for w in hidden) or re.match(r"^b_[0-9a-f]+$", focus):
            return None

    known = [{"scope": index.get(f.scope, f.scope), "label": f.label, "value": f.value[:170]}
             for f in active[-30:]]
    uncertain = [f for f in active if f.issue or not f.scope]
    unresolved = next((f for f in uncertain if _PART.search(f.value)), None)
    if not unresolved:
        unresolved = next((f for f in uncertain if not f.scope or _SCOPE.search(f.issue)), None)
    condition = unresolved.value[:90] if unresolved and names else ""
    # Local evidence can indicate a missing relationship even when the
    # extractor repeated a partial claim against a named object. Never send
    # whole original answers or qualifications from other business scopes.
    context = " ".join(f.value for f in active)
    variants = next((explicit_variants(f.value) for f in active if f.label == "可选类型"
                     and f.scope == "brand" and not f.issue), [])
    if not condition and len(names) > 1:
        partial = next((f for f in active if _PART.search(f.value)), None)
        if partial:
            condition = partial.value[:90]
    details = []
    for f in active:
        value = f.value
        for n in sorted(names.values(), key=len, reverse=True):
            value = value.replace(n, "")
        if not f.issue and not _GENERIC.fullmatch(value):
            details.append(f)
    if condition and len(names) > 1 and (_PART.search(condition) or unresolved and unresolved.issue == PICK_SCOPE):
        task = "适用范围"
    elif uncertain:
        task = "澄清含义"
        condition = uncertain[0].value[:90]
    elif _SPLIT.search(context) and not any(f.scope in index and (
            "负责" in f.value or "分工" in f.label or "负责人" in f.label) for f in active):
        task = "人员分工"
    elif variants and len(names) > 1 and not focus and not any(
            f.scope in index and any(v in f.value for v in variants) for f in active):
        task = "业务类型"
    # A small model may label both the business name and its actual
    # deliverables "服务项目". Only the latter adds a useful detail.
    elif names and not focus and details:
        return None
    elif len(names) == 2 and not focus:
        task = "业务差别"
    elif names:
        task = "经营特点"
    else:
        task = "具体业务"
    plan = {"task": task, "industry": industry, "businesses": names, "known": known,
            "condition": condition, "focus": focus or ""}
    if task == "业务类型":
        plan["variants"] = variants
    return plan, refs


def _repeated(question, previous):
    key = _key(question)
    return any(SequenceMatcher(None, key, _key(q)).ratio() >= 0.78 for q in previous if q)


def _object_choices(names, refs):
    # The interface can expand long lists without dropping any business.
    if len(names) < 2:
        return []
    return [{"text": value, "scope": refs[k]} for k, value in names.items()]


def _check(raw, plan, refs, previous):
    draft = _Draft.model_validate_json(raw)
    question = draft.question.strip()
    if not question:
        return None
    names = plan["businesses"]
    by_name = {value: refs[k] for k, value in names.items()}
    task = plan["task"]
    objects = task == "适用范围"
    if _repeated(question, previous):
        raise ValueError("请换一个没有问过的方向，已经问过就直接结束。")
    if (not _safe(question) or _RISK.search(question) or len(re.findall("[?？]", question)) > 1
            or len(re.findall(r"哪些|哪几|什么|怎么|如何|多少|哪个|哪类", question)) > 1
            or len(question) > 52 or re.search(r"\b[BSF]\d+\b|核心竞争力|差异化优势|品牌定位|赋能|价值主张", question)):
        raise ValueError("只问一个简短有用的问题，不问隐私、成绩或精确指标。")
    support = json.dumps([list(names.values()), [r["value"] for r in plan["known"]]], ensure_ascii=False)
    if set(_NUMBER.findall(question)) - set(_NUMBER.findall(support)):
        raise ValueError("问题里不要加入猜测的数字。")
    if task == "适用范围":
        condition = _key(plan["condition"])
        question = re.sub(r"支持(?:部分|有些)(?:可以|可|能)", "支持", question)
        if any(name in question for name in names.values()):
            raise ValueError("只问这项条件适用于哪些项目。不要在问题里写入任何一项业务名，业务将显示为选项。")
        if not any(condition[i:i + 2] in _key(question) for i in range(len(condition)-1)):
            raise ValueError("只问 condition 这件事适用于哪些业务，请引用其中的关键词。")
    if task == "具体业务" and re.search("特色|优势|定位|人群|客户群|卖点|品牌故事|价格|多少钱|如何|流程|最受欢迎", question):
        raise ValueError("先问平常提供哪些商品或服务，不问偏好或经营情况。")
    if task == "人员分工" and ("还是" in question or not re.search("谁|哪位|哪些人|怎么分工|如何分工", question)):
        raise ValueError("直接问各项业务分别由谁负责，不要把人名写进问题里。")
    detail = task in ("经营特点", "业务差别")
    if detail and re.search("最关心|最在意|最常问|最看重|主打|最喜欢|最关注|最常咨询|哪一点|区别|差异|不同|最受欢迎|更擅长|哪个多", question):
        raise ValueError("不要让商家比较、分析或猜顾客的想法。服务问具体负责哪些事，商品问实际做法。")
    scope = refs.get(draft.scope) or by_name.get(draft.scope)
    if not objects and draft.scope not in (None, "brand", "null", "") and not scope:
        raise ValueError("scope 必须是当前业务编号，问多项时填 null。")
    choices = []
    if objects:
        choices = _object_choices(names, refs)
        scope = None
    elif task == "业务类型":
        named = [name for name in by_name if name in question]
        if (len(named) != 1 or (scope and by_name[named[0]] != scope)
                or re.search(r"主打|最|更|偏好|不|没有", question)):
            key = next(iter(names))
            raise ValueError(f"主语只写「{names[key]}」，scope 写 {key}。问这一件提供哪些风格或种类，"
                             "选项已经列出，问题里不要列举。")
        scope = by_name[named[0]]
        choices = [{"text": v, "scope": scope} for v in plan["variants"]]
        # The chips already show the merchant's list. Remove a repeated
        # enumeration only when the complete list and its noun are explicit.
        enumeration = "[、和与及]".join(map(re.escape, plan["variants"]))
        question = re.sub("有" + enumeration + r"([一-龥]{1,5})吗[?？]?$", r"有哪些\1？", question)
        if any(v in question for v in plan["variants"]) or re.search("特点|区别|差别|不同|分别", question):
            raise ValueError("只问这件商品有哪些款式、风格或类型，不能列举选项，不要问区别。")
    elif task in ("人员分工", "澄清含义") or (task == "业务差别" and "分别" in question):
        # A pair of plausible assignments is especially easy to confuse with a fact.
        scope = None
    else:
        if detail:
            mentioned = [k for k in names if names[k] in question]
            if len(mentioned) == 1:
                scope = refs[mentioned[0]]
            elif len(mentioned) > 1:
                scope = None
            elif len(names) == 1:
                scope = next(iter(refs.values()))
        for text in dict.fromkeys(draft.choices):
            text = names.get(text, text)
            if task == "具体业务" and text in plan["industry"].split(" / "):
                continue
            if not _safe(text) or len(text) > 22 or _RISK.search(text):
                continue
            owner = by_name.get(text)
            if not owner and re.fullmatch("是|否|有|无|没有|支持|不支持|可以|不可以|不能|能|部分能|都能|不行", text):
                continue
            if not owner and (re.search(r"\d|[一二三四五六七八九十百千万]+(?:元|个|天|月|年|次)|准时|免费|包邮|交付|终身|限时|当天|次日|随时|保修|先生|女士", text)
                              or re.search("其他|其它|跳过|不清楚|不知道|自行填写|自定义", text)):
                continue
            if not any(c["text"] == text for c in choices):
                choices.append({"text": text, "scope": owner})
            if len(choices) == 5:
                break
        if len(choices) < 2:
            choices = []
        if len({c["scope"] for c in choices if c["scope"]}) > 1:
            scope = None
    why = draft.why if _safe(draft.why) and not _RISK.search(draft.why) and not _NUMBER.search(draft.why) else ""
    purpose = draft.purpose if _safe(draft.purpose) and not _RISK.search(draft.purpose) else ""
    exclusive = detail and any(re.match("不|不能|无法|没有|只|仅|部分|都不|全部", c["text"]) for c in choices)
    return dict(question=question, why=why, scope=scope, choices=choices,
                multiple=bool(choices and not exclusive and (objects or draft.multiple or task in ("具体业务", "业务类型"))),
                purpose=task if objects or task == "业务类型" else purpose or task)


def propose(client: ModelClient, profile: Profile, *, skipped=None, focus=None) -> dict:
    """Ask zero or one question. An explicit merchant focus reopens voluntary intake."""
    answered = [u.question for u in profile.inputs if u.question and u.status == "applied"]
    previous = list(dict.fromkeys([*answered, *profile.dismissed, *(skipped or [])]))
    result = dict(question="", why="", scope=None, choices=[], multiple=False,
                  purpose="", usage={}, model="")
    if profile.stopped or (not focus and (skipped or (profile.history and profile.history[-1].action == "skip"))):
        return result
    planned = _plan(profile, focus)
    if not planned:
        return result
    plan, refs = planned
    opening = plan["task"] == "具体业务" and not plan["known"] and not focus
    if opening and (answered or skipped or profile.dismissed):
        return result
    # Decisions are explainable from an allow-list of visible information.
    # Never send raw transcript, places or communication details to the model.
    result["basis"] = {"direction": plan["task"], "industry": plan["industry"],
                       "businesses": list(plan["businesses"].values()), "condition": plan["condition"]}
    if not focus and plan["task"] in {"适用范围", "人员分工", "澄清含义"}:
        subjects = _key(plan["condition"])
        if any((_SPLIT.search(q) or "谁" in q or "哪位" in q) if plan["task"] == "人员分工" else
               any(subjects[i:i+3] in _key(q) for i in range(len(subjects)-2))
               for q in previous):
            return result
    initial = {"industry": plan["industry"].split(" / ")[-1]} if opening else plan
    system = OPENING if opening else PROMPT
    if plan["task"] == "业务差别" and not focus:
        system = DETAIL
        initial = {"industry": plan["industry"].split(" / ")[-1], "businesses": plan["businesses"]}
    if plan["task"] == "业务类型":
        system = VARIANT
        initial = {"item": next(iter(plan["businesses"].values())), "options": plan["variants"]}
    request = initial
    for attempt in range(2):
        reply = client.complete(system, json.dumps(request, ensure_ascii=False))
        result["model"] = reply.model or client.model
        for key, count in reply.usage.items():
            result["usage"][key] = result["usage"].get(key, 0) + count
        try:
            checked = _check(reply.content, plan, refs, previous)
            if checked:
                checked["why"] = checked["why"] or {
                    "具体业务": "顾客可以判断这里是否提供所需的产品或服务。",
                    "适用范围": "顾客能核实这项条件是否适用于自己选的业务。",
                    "人员分工": "顾客知道应该向谁咨询。",
                    "业务差别": "顾客可以比较不同服务包含的内容。"
                }.get(plan["task"], "帮助顾客判断实际提供的内容是否符合需求。")
                return {**result, **checked}
            if not opening and plan["task"] != "适用范围":
                return result
            error = "先问商家平时做什么生意。" if opening else "先澄清 condition 对应的业务，不能自行推断归属。"
        except ValidationError:
            error = "仅输出 JSON 对象。question 和 purpose 为字符串，choices 只能是字符串数组。"
        except ValueError as exc:
            error = str(exc)
        if not attempt:
            request = {**initial, "repair": error}
    # An invalid answer never becomes evidence. The caller can open the
    # existing profile for review or let the user continue in their own words.
    result["why"] = "没有生成可靠的新问题，已保留当前资料。"
    return result
