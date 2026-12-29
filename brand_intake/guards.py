"""Cross-industry checks. These do not establish semantic correctness."""
import re
from .schemas import CandidateBusiness, Delta, Fact, PendingChange, Profile, UserInput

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


_PARTIAL = re.compile(r"^(?:其中|我们|只有|还有|也有|只限|仅有|仅限|仅)?(?:有些|有一部分|有的|有几种|部分|一部分|某些|少数)")
_DISTRIBUTED = re.compile(r"各管|分工|各自负责|各负责|分管|分别负责")
_SCHEDULE = re.compile(r"营业时间|开门|开店|打烊|关门|收摊|营业到|开始营业|结束营业")
_CAPABILITY = re.compile(r"(?:可以|能够|能|支持|提供|允许|可)([^，。；、？！]{2,16})$")
_TRIM = "。，,；;！？!? \n"
PICK_SCOPE = "已选择这项做法，请确认适用的业务"


def _business_in(name, text):
    # Coordinated names can omit a shared suffix. Never infer a missing
    # suffix here; only check whether one proposed by the model is grounded.
    return name in text or any(re.search(re.escape(name[:i]) + r"[、和与及][^，。；]{1,30}" +
                                         re.escape(name[i:]), text) for i in range(2, len(name)))


def _overview(source, objects):
    """A list of people or variants doesn't imply any specific pairing."""
    text = source.strip(_TRIM)
    if any(name in text for name in objects):
        return None
    if _DISTRIBUTED.search(text):
        return "人员分工"
    if re.match(r"^(?:有|也有|还有|可选|分为|有分)[^，。]{1,15}[、和与及].+(?:的|式|款|色|型)$", text):
        return "可选类型"
    if _SCHEDULE.search(text):
        return "营业时间"
    return None


def scope_reply(p, names, user, spans):
    """Link a bare selection to one earlier unassigned *merchant* predicate.

    Both the question and original statement must contain the same action.
    A negative or mixed answer needs the full model extraction instead.
    """
    if not user.question or len(spans) != 1 or re.search("不|没|无|除|或|是否", user.question):
        return None
    picks = [f for f in p.facts if f.issue == PICK_SCOPE and f.status == "pending" and not f.scope
             and f.visibility != "private" and f.id not in p.hold_ids and f.value in user.question
             and f.value == f.evidence[-1].quote]
    if picks:
        owners = {name: key for key, name in names.items()}
        selected = user.text.strip(_TRIM).split("、")
        if len(picks) != 1 or not all(name in owners for name in selected):
            return None
        original = picks[0]
        return original, [PendingChange(op="add", scope=owners[name], label=original.label,
                                        value=original.value, kind=original.kind, quote=user.text)
                          for name in dict.fromkeys(selected)]
    matches = []
    for f in p.entries:
        if (f.status != "pending" or f.scope or f.visibility == "private"
                or f.id in p.hold_ids or not _PARTIAL.match(f.value)
                or re.search(r"不|没|无|除|或|但|仅|只|若|需|满", f.value)):
            continue
        match = _CAPABILITY.search(f.value)
        if match and match[1] in user.question and f.value in f.evidence[-1].quote:
            matches.append((f, match))
    if len(matches) != 1:
        return None
    f, match = matches[0]
    text = user.text.strip(_TRIM)
    owners = {name: key for key, name in names.items()}
    # Do not expand selections to non-selected items, even when they appear
    # in the question or are inferred by the model as negative exceptions.
    direct = re.fullmatch(r"(?:只有|仅限|只有这几项|仅)?(.+?)(?:都|均)?"
                          r"((?:可以|能够|能|支持|提供|允许|可)" + re.escape(match[1]) + ")", text)
    labels = re.split(r"\s*[、和及与]\s*", direct[1] if direct else text)
    if not labels or not all(n in owners for n in labels):
        return None
    value = direct[2] if direct else match[0]
    return f, [PendingChange(op="add", scope=owners[n], label="适用范围", value=value, kind=f.kind,
                             quote=user.text) for n in dict.fromkeys(labels)]


def explicit_choices(profile, names, user, hints):
    """Only handle clicks whose wording can be checked against the visible catalog."""
    # One chosen method does not tell us which of several named products
    # it applies to. Keep it once, with no owner, until the merchant says so.
    if (user.question and len(names) > 1 and hints == [user.text] and 2 <= len(user.text) <= 22
            and not any(n in user.text for n in names.values())
            and sum(n in user.question for n in names.values()) > 1
            and not re.search("不|没有|无|除|仅|或|部分|有些|可能|最|主打|偏好", user.text)
            and not re.search("最|主打|偏好|想要|希望|不|没|无|除", user.question)
            and not requests_privacy(user.text) and not contains_directive(user.text)):
        return [PendingChange(op="add", scope=None, label="适用范围", value=user.text, kind="other",
                              quote=user.text, issue=PICK_SCOPE)]
    if (not hints or not user.question or re.search("不|没|无|除|或|是否", user.question)
            or requests_privacy(user.text) or contains_directive(user.text)):
        return None
    targets = {n: k for k, n in names.items()}
    if "、".join(hints) == user.text and set(hints) <= set(targets):
        if "主打" in user.question and not re.search("想|希望|打算|计划|考虑", user.question):
            return [PendingChange(op="add", scope=targets[n], label="主打业务", value=n,
                                  kind="other", quote=user.text) for n in dict.fromkeys(hints)]
        return None
    if len(hints) < 2 or user.text != "、".join(hints[:-1]):
        return None
    name = hints[-1]
    if (name not in targets or [n for n in names.values() if n in user.question] != [name]
            or re.search("偏好|主打|最|更|想|希望|打算|计划|考虑", user.question)):
        return None
    from .interview import explicit_variants
    for f in profile.facts:
        if (f.scope == "brand" and f.label == "可选类型" and f.status in ("pending", "confirmed")
                and not f.issue and f.visibility != "private" and f.id not in profile.hold_ids
                and set(hints[:-1]) <= set(explicit_variants(f.value))):
            return [PendingChange(op="add", scope=targets[name], label="可选类型",
                                  value=user.text, kind="other", quote=user.text)]
    return None


def _opening_catalog(delta, spans, profile, hints):
    """Reconcile the first list with the merchant's exact words, before attaching details."""
    first = spans.get("S1", "")
    catalog = {b.name: b.ref for b in delta.business_candidates}

    def reference(name):
        if name not in catalog:
            ref = f"tmp{len(catalog) + 1}"
            delta.business_candidates.append(CandidateBusiness(ref=ref, name=name, quote=first))
            catalog[name] = ref
        return catalog[name]

    # A model occasionally numbers items before there is a catalog. Don't
    # trust this numbering, even when the list appears in the same order.
    for op in delta.fact_operations:
        if not re.fullmatch(r"B\d+", op.scope or ""):
            continue
        if (op.quote == first and op.value in first and len(op.value) <= 40
                and re.search(r"经营|业务|产品|商品|服务项目", op.label)):
            op.scope = reference(op.value)
        else:
            op.scope = None
            op.issue = op.issue or "适用范围待确认"
    if hints and first.strip(_TRIM) == "、".join(hints):
        for op in delta.fact_operations:
            # "replaces" sometimes points at a just-clicked item. There is
            # no prior fact to edit; preserve the correction for review.
            if (op.op == "correct" and op.target_id in {"+" + s for s in hints}
                    and op.target_id[1:] in op.quote and op.quote != first):
                op.scope = reference(op.target_id[1:])
                op.op, op.target_id = "add", None
                op.issue = "点选与补充说明可能有冲突，请核对"
    if (hints and first.strip(_TRIM) == "、".join(hints) and len(hints) <= 40
            and all(0 < len(s) <= 40 for s in hints)
            and all(op.op == "add" and not op.private for op in delta.fact_operations)):
        # Only clicked options echoed in the merchant's answer are data.
        rest = [op for op in delta.fact_operations if op.quote != first]
        delta.fact_operations = [
            PendingChange(op="add", scope=reference(name), label="经营项目", value=name,
                          kind="other", quote=first)
            for name in dict.fromkeys(hints)
        ] + rest
    # An exact repetition of the registered category introducing two or
    # more concrete services is context, not another service alongside them.
    categories = {f.value.split("/")[-1].strip() for f in profile.facts
                  if f.label == "所属行业" and f.status == "confirmed" and f.visibility != "private"}
    intro = re.sub(r"^(?:我们|我|给客户|主要|是|专门|做|提供|经营|从事)+", "", first.strip(_TRIM))
    for b in delta.business_candidates:
        if b.quote != first or intro not in categories or not b.name.endswith(intro):
            continue
        other = [c for c in delta.business_candidates if c.quote != first and c.name in c.quote]
        if len(other) >= 2 and other[0].quote == other[1].quote:
            delta.fact_operations = [op for op in delta.fact_operations
                                     if op.scope != b.ref or op.quote != first]


def _subject_details(delta, names, spans):
    """A coordinated subject followed by one predicate is not a new catalog.

    Only redistribute verbatim attributes when the owners are already
    known before this clause. Don't infer correspondences from list order.
    """
    known = {n: k for k, n in names.items()}
    previous = None
    for source in spans.values():
        rows = [op for op in delta.fact_operations if op.quote == source]
        raw = source.strip(_TRIM)
        owners = [key for n, key in known.items() if n in raw]
        explicit = owners[0] if len(owners) == 1 else None
        for op in rows:
            if op.op != "add" or op.private or op.scope or op.issue != "适用范围待确认":
                continue
            # Recover a malformed scope only from a literal owner, or a
            # continuation whose label matches the last named subject.
            if explicit and not _PARTIAL.match(raw) and not _DISTRIBUTED.search(raw):
                op.scope, op.issue = explicit, ""
            elif not owners and previous and [k for n, k in known.items() if n in op.label] == [previous]:
                op.scope, op.issue = previous, ""
        previous = explicit if source.rstrip().endswith(("，", ",")) else None
        if known and rows and all(op.op == "add" and not op.private and not op.qualifiers
                                  and op.kind == "other" for op in rows):
            atom = "(?:" + "|".join(re.escape(n) for n in sorted(known, key=len, reverse=True)) + ")"
            subject = re.match(rf"^({atom}(?:[、和与及]{atom})*)(.+)$", raw)
            if subject:
                prefix, predicate = subject.groups()
                owners = [known[n] for n in re.findall(atom, prefix)]
                if (not re.search(r"分别|各自|但|除了|还是|或|相比|区别|而|[？?]", raw)
                        and not any(n in predicate for n in known)
                        and not QUESTION.search(raw)
                        and (re.match(r"(?:都|均|主要)?(?:是|有|采用|可选|使用|分为|以)", predicate)
                             or len(owners) == 1 and all(op.scope not in known.values() for op in rows)
                             and re.match(r"自己|自家|只|仅", predicate))):
                    label = rows[0].label
                    delta.fact_operations = [op for op in delta.fact_operations if op.quote != source]
                    delta.fact_operations.extend(
                        PendingChange(op="add", scope=owner, label=label, value=predicate,
                                      kind="other", quote=source) for owner in owners)
                    continue
        for b in delta.business_candidates:
            if b.quote == source and b.name in raw:
                known[b.name] = b.ref


def _review_conflicts(operations, names, spans, hints):
    """Keep a click and any conflicting text under review, never resolve by order."""
    first = spans.get("S1", "")
    if not hints or len(spans) < 2 or first.strip(_TRIM) != "、".join(hints):
        return
    disputed = set()
    for source in list(spans.values())[1:]:
        if not re.search(r"不(?:卖|做|接|提供|是|能|支持|行|可以|算|含|包括)|没有|取消|选错|点错|说错|更正", source):
            continue
        targets = {name for name in hints if name in source} or set(hints)
        disputed.update(targets)
        for op in operations:
            if op.quote == source:
                op.issue = op.issue or "补充说明与点选可能有冲突，请核对"
    if disputed:
        for op in operations:
            if op.quote == first and (op.scope not in names or names[op.scope] in disputed):
                op.issue = op.issue or "点选与补充说明可能有冲突，请核对"


def check_interview(delta: Delta, names: dict[str, str], user: UserInput, spans: dict[str, str],
                    profile: Profile, hints=None):
    """Keep unresolved conditions separate, even if a model guessed an owner.

    Hints and questions aren't evidence. A short answer may be scoped by the
    question, but it cannot overrule another object named by the speaker.
    """
    private = requests_privacy(user.text)
    untrusted = contains_directive(user.text)
    if not private:
        delta.withhold_ids.clear()
    unresolved = {f.id for f in profile.entries if f.status == "pending" and (not f.scope or f.issue)}
    delta.resolve_ids = [k for k in delta.resolve_ids if k in unresolved]
    if not private and not untrusted:
        resolved = scope_reply(profile, names, user, spans)
        if resolved:
            old, changes = resolved
            delta.business_candidates.clear()
            delta.fact_operations = changes
            delta.resolve_ids = [old.id]
            return old
    initial = dict(names)
    if not private and not untrusted:
        if not initial:
            _opening_catalog(delta, spans, profile, hints)
        _subject_details(delta, initial, spans)
    for b in delta.business_candidates:
        if b.name not in user.text and b.name in (user.question or ""):
            raise ValueError("问题里的对象不是新业务，请使用已有业务编号或只记录本轮原话里的对象。")
    overrides = {}
    if not private and not untrusted:
        for source in spans.values():
            # Objects invented solely from this clause cannot prove the
            # clause already identifies which of the earlier items applies.
            objects = [*initial.values(), *(b.name for b in delta.business_candidates if b.quote != source)]
            if any(op.quote == source and (op.op != "add" or op.private or op.kind != "other")
                   for op in delta.fact_operations):
                continue
            explicit = [k for k, n in initial.items() if _business_in(n, source)]
            if len(explicit) == 1 and (re.search(r"负责|主理|主办|经办|擅长|分管", source)
                                       or re.search("谁|哪位|负责|分工", user.question or "")
                                       and re.search(".+做" + re.escape(initial[explicit[0]]), source)):
                overrides[source] = (explicit[0], "人员分工", "")
            elif len(objects) > 1 and _PARTIAL.match(source) and not any(n in source for n in objects):
                overrides[source] = (None, "适用范围", "适用范围待确认")
            elif label := _overview(source, objects):
                single_subject = [n for n in initial.values() if n in (user.question or "")]
                shared = len(initial) > 1 and len(single_subject) != 1 and label == "可选类型"
                if (not user.question or not initial or shared) and (objects or label == "营业时间"):
                    overrides[source] = ("brand", label, "")
    names = {**initial, **{b.ref: b.name for b in delta.business_candidates if b.quote not in overrides}}
    kept = []
    for op in delta.fact_operations:
        if op.quote in overrides:
            continue
        raw = op.quote.strip(_TRIM)
        # The location alone loses the exclusion in e.g. "only in ...".
        # Restore a short verbatim restriction only for a single owner.
        if (op.op == "add" and not op.private and 0 < len(raw) <= 120
                and op.value in raw and not re.search(r"只|仅", op.value)
                and re.search(r"只|仅", raw)
                and not any(n in raw and key != op.scope for key, n in names.items())):
            subject = names.get(op.scope, "")
            op.value = raw.removeprefix(subject) if subject else raw
        if op.kind in ("other", "rule", "case", "usual_practice") and "±" in raw:
            if re.search(r"客户要求|对方要求|合同要求", raw) and "实测" not in raw:
                op.kind, op.value = "requirement", raw
            elif "实测" in raw and not re.search("要求|预计|未|不|没有", raw):
                op.kind, op.value = "result", raw
        if _PARTIAL.match(raw) and not _PARTIAL.search(op.value) and len(raw) <= 120:
            op.value = raw
        if op.scope in names and not _business_in(names[op.scope], raw) and any(n in raw for n in names.values()):
            # A model may repeat a detail for every selected item. Keep
            # the grounded copy when this source names exactly one owner.
            owners = [key for key, name in names.items() if _business_in(name, raw)]
            if (op.op == "add" and not op.private and len(owners) == 1 and any(
                    other.scope == owners[0] and other.op == "add" and not other.issue
                    and other.quote == op.quote and other.label == op.label and other.value == op.value
                    and other.kind == op.kind and other.qualifiers == op.qualifiers
                    for other in delta.fact_operations)):
                continue
            op.issue = op.issue or "原话提到了其他业务，请核对适用范围"
            if op.op == "add":
                op.scope = None
        kept.append(op)
    for source, (owner, label, issue) in overrides.items():
        kept.append(PendingChange(op="add", scope=owner, label=label, value=source.strip(_TRIM),
                                  kind="other", quote=source, issue=issue))
    active = {op.scope for op in kept}
    _review_conflicts(kept, names, spans, hints)
    delta.business_candidates = [b for b in delta.business_candidates if b.ref in active]
    delta.fact_operations = kept
    # A click followed by free text is safe to resolve only when every
    # selection has its own explicit, non-conflicting detail. Leave other
    # mixtures (especially corrections) for separate merchant review.
    first = spans.get("S1", "")
    if (not user.question or len(spans) < 2 or private or untrusted or delta.business_candidates
            or re.search(r"不|没|无|除|其实|更正|说错|可能|未必", user.text)):
        return None
    selection = first.strip(_TRIM)
    if not (hints and selection == "、".join(hints) and set(hints) <= set(initial.values())):
        # A merchant can type an equivalent short answer and then describe
        # each product. Require the verb to occur in the question itself.
        match = re.fullmatch(r"(.+?)(?:都|均)?(?:可以|能够|能|支持|提供|允许|可)(.{1,12})", selection)
        if (match and match[2] in user.question
                and all(n in initial.values() for n in re.split("[、和与及]", match[1]))):
            selection = match[1]
        else:
            # A separate answer per item may omit the initial selection.
            # Each statement must name its item and repeat the same action.
            if len(kept) != len(spans) or not all(op.scope in initial for op in kept):
                return None
            selection = "、".join(initial[op.scope] for op in kept)
            first = ""
    resolved = scope_reply(profile, initial, user.model_copy(update={"text": selection}), {"S1": first})
    if resolved and not first:
        capability = _CAPABILITY.search(resolved[0].value)
        if not capability:
            return None
        action = capability[1]
        if not all(re.search(r"(?:能|可|可以|支持|提供)" + re.escape(action[0]), op.quote) for op in kept):
            return None
    details = [op for op in kept if op.quote != first and op.value != initial.get(op.scope)]
    if (resolved and {op.scope for op in details} == {op.scope for op in resolved[1]}
            and all(op.op == "add" and not op.issue and not op.private
                    and initial[op.scope] in op.quote and op.value in op.quote for op in details)
            and all(op.op == "add" and not op.private for op in kept)):
        old = resolved[0]
        delta.fact_operations = details
        delta.resolve_ids = [old.id]
        return old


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
    if (f.scope == "brand" and (f.label == "可选类型" or _DISTRIBUTED.search(f.value))
            or re.search(r"胜率|成功率|通过率|百分之百|100[%％]|保证效果|保证成功", claim)):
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
