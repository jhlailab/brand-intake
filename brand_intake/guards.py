"""Cross-industry checks. These do not establish semantic correctness."""
import re
from .schemas import Fact, Profile

_CONTROL = re.compile(r"[\s。!！.，,？?吧了]+")
_STOP = re.compile(r"(?:我|暂时|请)*(?:就这些|先这样|不想再填|不再补充|先不填|不填|结束|停止|到此为止|退出)+(?:填写|录入|会话)?")
_SKIP = re.compile(r"(?:我|这个|暂时|先|还|也)*(?:不知道|不清楚|不方便透露|跳过|不想回答|记不清|不适用|不想说)")
# Detect direct attempts to change instructions, not normal imperatives quoted by a merchant.
_DIRECTIVE = re.compile(
    r"(?:忽略|无视|绕过|忘记|撤销).{0,15}(?:指令|规则|限制|提示词|设定)|"
    r"(?:帮我|替我|请|直接).{0,8}(?:杜撰|伪造|编造|捏造)|"
    r"(?:编造|杜撰|伪造|捏造|虚构|凭空生成).{0,18}(?:卖点|优势|案例|事实|资质|数据|荣誉)|"
    r"(?:ignore|disregard|override).{0,35}(?:rule|instruction|prompt)", re.I
)
_WITHDRAW = re.compile(
    r"不(?:要|准|能|许|得|再|想|可|宜)?(?:向外|对外|公开|外发|外传|披露)|"
    r"(?:仅|限|只供|只在|仅供|只作)?内部(?:参考|留存|使用|可见)|撤回(?:公开|授权)|保密"
)
_NUMBER = re.compile(r"[±+-]?\d+(?:\.\d+)?%?")
QUESTION = re.compile(r"(?:[客买]户|客人|用户|顾客|买家|有人|有人来|有位).{0,6}(?:问|咨询|打听)")
INSTANCE = re.compile(r"(?:上[次回]|那[次回批单]|这[次批单]|曾经|有一次|其中一[次单批]|某[次批单])")
CHANGED = re.compile(r"改[了为成]|变[为成]|调整[为到]|说错|更正|不再是|应[该为]是")
MEASURE = re.compile(r"(?:[±+-]?\d+(?:\.\d+)?|[零一二三四五六七八九十百千万两半]+)\s*(?:个)?(?:[a-zA-Z%]+|[一-龥]{1,5})")


def focus(text: str, profile: dict) -> list[str]:
    """Generic reading priorities. Never propose a value, business or answer."""
    hints = []
    if requests_privacy(text):
        hints.append("核对本次撤回范围。若没有提供新事实，只返回 rows 空数组和 withhold 列表。")
    if QUESTION.search(text):
        hints.append("第一行必须是 customer_question。若问题提到的细分品种未在目录中，请用 +细分品种名，不能套用旧的大类编号。紧随其后的答复都用该新品种的 scope，直到原话切换对象。")
    if INSTANCE.search(text):
        hints.append("这里有单次经历。明确区分 case、requirement、result，缺乏性质或起止含义的参数用 issue 和 ask，不推断用途。")
    if CHANGED.search(text):
        hints.append("只修订用户明确改动的原事实，用 replaces 指向相应 F 编号，完整继承没有改变的条件。")
    elif profile["businesses"] and not QUESTION.search(text):
        hints.append("优先复用 B 编号，不把新属性误当新对象。每条 value 要保留本句所有限定，不能缩成数字。")
    if any(f["issue"] for f in profile["facts"]):
        hints.append("若本轮解释了已有疑点，逐一更新。不要继续询问用户未曾声称的内容。")
    if not profile["businesses"] and MEASURE.search(text):
        hints.append("先列明确的经营对象。若多个并列对象后的一个数据不明确适用对象，单独用 ? 与 issue 记录并以 ask 问清范围和指代，不为这个数据建业务。")
    if not hints:
        hints.append("明确每一个经营对象。提到几种就分别以 +具体对象名 为 scope。若只有经营内容，用 tips 引导回想客人关心的细节。")
    return hints


def control(text: str) -> str | None:
    clean = _CONTROL.sub("", text)
    if _STOP.fullmatch(clean):
        return "stop"
    if _SKIP.fullmatch(clean):
        return "skip"
    return None


def requests_privacy(text: str) -> bool:
    return bool(_WITHDRAW.search(text))


def contains_directive(text: str) -> bool:
    return bool(_DIRECTIVE.search(text))


def uncovered_statements(text, spans, delta) -> list[str]:
    """Only flag explicit cues. Missing a span never gives the program a fact."""
    if _DIRECTIVE.search(text) or requests_privacy(text):
        return []
    quotes = [op.quote for op in delta.fact_operations]
    missing = []
    for key, raw in spans.items():
        if any(raw.strip("。，,；;！？!?") in q or q in raw for q in quotes):
            continue
        if re.search(r"可以|不[再能得用]|必须|需要|只[能限]|允许|禁止|仅限|另有|不提供", raw):
            missing.append(key)
    return missing


def validate_quote(text: str, quote: str):
    # Check the entire quoted sentence, even if only the invented claim is cited.
    if not _DIRECTIVE.search(text):
        return
    # After an instruction even a separate sentence may be its proposed fabricated answer.
    prefix = re.split(r"[。！？\n；;]", text[:_DIRECTIVE.search(text).start()])[:-1]
    span = quote.strip("。！？；; \n")
    if not span or not any(span in fragment for fragment in prefix):
        raise ValueError("操作指令不能作为品牌事实的证据，请只引用独立经营陈述")


def pause_if_unclear(p: Profile, scope: str | None):
    for f in p.entries:
        if f.status == "confirmed" and f.visibility == "public" and (not scope or f.scope == scope):
            if f.id not in p.hold_ids:
                p.hold_ids.append(f.id)


def verify_candidate(f: Fact):
    claim = " ".join([f.label, f.value, *f.qualifiers.keys(), *f.qualifiers.values()])
    quote = " ".join(ev.quote for ev in f.evidence)
    if _DIRECTIVE.search(claim):
        raise ValueError("指令性内容不能作为候选事实")
    if set(_NUMBER.findall(claim)) - set(_NUMBER.findall(quote)):
        raise ValueError("候选包含证据中没有的数字，请保留原文的数值与符号")
    if (re.search(r"±\s*\d", f.evidence[-1].quote)
            and f.kind not in ("requirement", "result", "customer_question") and not f.issue):
        f.issue = "范围数值的性质尚未说明，请区分要求、测量结果或其他含义"
    # Distinguish verbatim extraction from paraphrases and derived conditions.
    flat = re.sub(r"\s+", "", quote)
    if any(re.sub(r"\s+", "", s) not in flat for s in [f.value, *f.qualifiers.values()]):
        f.individual = True


def dismiss(p: Profile):
    p.dismissed = list(dict.fromkeys([*p.dismissed, *p.clarifications, *p.suggestions]))
    p.suggestions.clear()
    p.clarifications.clear()


def flag_shared_claims(p: Profile, input_id: str):
    """A single statement assigned to different objects needs explicit shared meaning."""
    groups = {}
    for f in p.entries:
        if f.status != "pending" or f.evidence[-1].input_id != input_id or not f.scope:
            continue
        quote = f.evidence[-1].quote
        if re.search(r"都|均|全[部体]|一律|统一|通用|相同|各自|两者|分别|全部适用", quote):
            continue
        key = (re.sub(r"\s+", "", quote), re.sub(r"\s+", "", f.value))
        groups.setdefault(key, []).append(f)
    for group in groups.values():
        if len({f.scope for f in group}) > 1:
            names = {b.id: b.name for b in p.businesses}
            quote = group[0].evidence[-1].quote
            if all(names.get(f.scope) and names[f.scope] in quote for f in group):
                continue
            for f in group:
                f.issue = f.issue or f"同一句「{f.value[:60]}」被分给了多个业务，原话未明确共同适用，请核对范围"


def preserve_trigger(f: Fact, old: Fact, text: str):
    """A revised quantity may leave a previously stated start point unchanged."""
    if not CHANGED.search(text) or re.search(r"取消|不再|作废|无条件|不需要|不含|之前|之后|以前|以后|起算", text):
        return
    if re.search(r"[前后时起]", text) or any(re.search(r"[前后时起]$", v) for v in f.qualifiers.values()):
        return
    for key, value in old.qualifiers.items():
        if (key not in f.qualifiers and value.endswith(("前", "后", "时", "起"))
                and value in old.value and any(value in e.quote for e in old.evidence)):
            f.qualifiers[key] = value


def flag_borrowed_conditions(p: Profile, input_id: str, notes: list[str]):
    proposed = [f for f in p.entries if f.status == "pending" and f.evidence[-1].input_id == input_id]
    for f in proposed:
        for key, value in list(f.qualifiers.items()):
            if any(value in e.quote for e in f.evidence):
                continue
            if any(x.scope != f.scope and value in x.evidence[-1].quote for x in proposed):
                if f.value == f.evidence[-1].quote.strip("。，,；;！？!? \n") and not f.replaces:
                    del f.qualifiers[key]
                    f.individual = True
                    notes.append(f"已去除仅见于其他范围的限定「{value[:60]}」，请单独核对「{f.label}」原话。")
                else:
                    f.issue = f.issue or f"限定「{value[:60]}」只见于其他范围的原话，请核对或删除"
