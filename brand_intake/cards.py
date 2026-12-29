"""Confirmation-first completion of the nine GEO fields.

The model proposes candidates and one question per turn. The program checks every
candidate against the merchant's own words, and only a merchant action turns a
candidate into confirmed content or allows it for writing."""
from __future__ import annotations

import json
import re
import time
from difflib import SequenceMatcher
from pathlib import Path
from typing import Literal

from filelock import FileLock, Timeout
from pydantic import Field, ValidationError

from .engine import locate
from .model_client import ModelClient, ModelError
from .nine import Base, FieldKey, LABELS, MODEL_FIELDS, check_value, clean
from .nine import missing_base as missing_base_fields
from .schemas import Record, Short, now, uid
from .store import atomic_json

PROMPT = (Path(__file__).parent / "prompts" / "cards.md").read_text(encoding="utf-8")
MAX_TURNS = 12
MAX_CANDIDATES = 12
MAX_CHOICES = 40
# A product name is short; a detail sentence is longer. Blobs are rejected per field.
TEXT_LIMITS = {"main_products": 20, "brand_features": 30, "feature_details": 120,
               "average_order_value": 30, "target_customers": 30, "brand_positioning": 60}
SCOPED_FIELDS = ("brand_features", "feature_details", "average_order_value", "target_customers",
                 "brand_positioning")
ASK_ORDER = ("feature_details", "brand_features", "target_customers", "average_order_value",
             "brand_positioning")
# A web session reuses its own id so the nine-field record travels with the profile.
_ID = re.compile(r"^[vis]_[0-9a-f]{16}$")
_DIGIT = re.compile(r"\d+(?:\.\d+)?")
_SENSITIVE = re.compile(r"电话|手机|微信|邮箱|联系方式|身份证|地址|门牌|[\w.+-]+@[\w.-]+|\d{7,}")
_RISK = re.compile(r"胜率|成功率|通过率|保证|承诺|包获|第一名|全国第一|行业领先|百分百|最优秀|国家级|权威认证")
_PROGRAM_CHOICES = re.compile(r"其他|其它|跳过|不清楚|不知道|以上都不|自己填|自定义|以上均|以上都|两者都有|都适用")
_JARGON = re.compile(r"核心竞争力|差异化|赋能|价值主张|品牌定位|目标客群|客群|品牌故事|卖点")
_PUNCT = re.compile(r"[\s，。、；;：:！!？?“”\"'‘’（）()《》〈〉\-—…·,\.]")


class Value(Record):
    id: str = Field(default_factory=lambda: uid("v"))
    field: FieldKey
    text: str = Field(min_length=1, max_length=300)
    applies_to: str = Field(default="", max_length=40)
    status: Literal["pending", "confirmed", "rejected", "superseded"] = "pending"
    source: Literal["model", "user"] = "model"
    basis: str = Field(default="", max_length=300)
    replaces: str = Field(default="", max_length=40)
    needs_scope: bool = False
    edited: bool = False
    cleaning: bool = False
    reviewed: bool = False
    at: str = Field(default_factory=now)


class Turn(Record):
    n: int = Field(ge=1)
    field: str = Field(default="", max_length=40)
    context_checked: bool = False
    question: str = Field(default="", max_length=120)
    choices: list[Short] = Field(default_factory=list)
    multiple: bool = True
    why: str = Field(default="", max_length=200)
    selected: list[Short] = Field(default_factory=list)
    text: str = Field(default="", max_length=3000)
    skipped: bool = False
    processed: bool = False
    recorded: bool = False
    candidates: list[str] = Field(default_factory=list)
    notes: list[Short] = Field(default_factory=list)
    raw: str = Field(default="", max_length=12000)
    repairs: list[Short] = Field(default_factory=list)
    error: str = Field(default="", max_length=400)
    model: str = Field(default="", max_length=120)
    latency_ms: int = 0
    calls: int = 0
    at: str = Field(default_factory=now)

    @property
    def answered(self) -> bool:
        return self.skipped or bool(self.selected) or bool(self.text.strip())


class Intake(Record):
    schema_version: Literal["3.0"] = "3.0"
    id: str = Field(default_factory=lambda: uid("i"), pattern=_ID.pattern)
    base: Base = Field(default_factory=Base)
    values: list[Value] = Field(default_factory=list)
    turns: list[Turn] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)
    shared: list[str] = Field(default_factory=list)
    finished: bool = False
    error: str = Field(default="", max_length=400)
    model: str = Field(default="", max_length=120)
    created: str = Field(default_factory=now)
    updated: str = Field(default_factory=now)

    @property
    def open_turn(self) -> Turn | None:
        t = self.turns[-1] if self.turns else None
        return t if t is not None and not t.answered and not t.processed else None


class Candidate(Record):
    field: str
    text: str
    basis: str = ""
    applies_to: str | None = None
    replaces: str | None = None


class Question(Record):
    field: str
    text: str
    choices: list[str] = Field(default_factory=list)
    multiple: bool = True
    why: str = ""


class Reply(Record):
    candidates: list[Candidate] = Field(default_factory=list, max_length=MAX_CANDIDATES)
    question: Question | None = None


class CardStore:
    def __init__(self, root: Path | str):
        self.root = Path(root) / "cards"
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, cid: str) -> Path:
        if not isinstance(cid, str) or not _ID.fullmatch(cid):
            raise ValueError("无效的填写记录 ID")
        return self.root / (cid + ".json")

    def list(self) -> list[str]:
        return sorted((p.stem for p in self.root.glob("i_*.json") if _ID.fullmatch(p.stem)),
                      key=lambda s: (self.root / (s + ".json")).stat().st_mtime, reverse=True)

    def read(self, cid: str) -> Intake:
        path = self.path(cid)
        try:
            state = Intake.model_validate_json(path.read_bytes())
        except FileNotFoundError:
            raise ValueError("找不到这条填写记录") from None
        except ValidationError:
            raise ValueError(f"填写记录无效，已保留原文件 {path.name}") from None
        if state.id != cid:
            raise ValueError("填写记录 ID 与文件不一致")
        return state

    def save(self, state: Intake) -> Intake:
        data = state.model_dump(mode="json")
        Intake.model_validate(data)
        atomic_json(self.path(state.id), data)
        return state

    def locked(self, cid: str):
        try:
            with FileLock(str(self.path(cid)) + ".lockfile", timeout=1):
                yield
        except Timeout:
            raise ValueError("这条填写记录正在更新，请稍后再试") from None


# --- what the merchant actually said -------------------------------------------------------


def merchant_words(state: Intake) -> list[str]:
    """Only the merchant's own words: scrubbed notes, selected options, typed answers and manual edits."""
    words = []
    for t in state.turns:
        words.extend(t.selected)
        if t.text.strip():
            words.append(t.text)
    words.extend(v.text for v in state.values if v.status == "confirmed" and (v.source == "user" or v.edited))
    return list(dict.fromkeys(words))


def scrub(text: str) -> str:
    """Drop contact details a merchant may have pasted into the optional notes."""
    # Remove only sensitive clauses so that adjacent business facts survive.
    parts = re.split(r"([，,。；;\n])", text)
    return "".join(part if not _SENSITIVE.search(part) else "[已隐藏]" for part in parts)


def _digits_ok(text: str, corpus: str) -> bool:
    return all(d in corpus for d in _DIGIT.findall(text))


def _similar(question: str, previous: list[str]) -> bool:
    key = _PUNCT.sub("", question)
    return any(SequenceMatcher(None, key, _PUNCT.sub("", q)).ratio() >= 0.8 for q in previous if q)


def _words_of(current: Turn | None) -> dict[str, str]:
    words = {}
    if current is not None:
        for i, w in enumerate([w for w in [current.text.strip(), *current.selected] if w], 1):
            words[f"S{i}"] = w
    return words


def next_field(state: Intake, focus: str | None = None, proposed: list[Value] = ()) -> str | None:
    """Suggest a field while leaving question order to the model."""
    if focus:
        return focus
    live = [v for v in state.values if v.status in ("confirmed", "pending")]
    asked = [t.field for t in state.turns if t.question]
    for f in ("main_products", *ASK_ORDER):
        if f in state.skipped:
            continue
        if any(v.field == f for v in [*live, *proposed]):
            continue
        if f in asked:
            continue
        return f
    return next(iter(remaining_fields(state)), None)


def request_for(state: Intake, current: Turn | None, focus: str | None) -> dict:
    confirmed = {}
    for key in MODEL_FIELDS:
        rows = [{"id": v.id, "text": v.text} for v in state.values if v.field == key and v.status == "confirmed"]
        if rows:
            confirmed[key] = rows
    recent = [{"field": t.field, "question": t.question, "selected": t.selected, "text": t.text,
               "skipped": t.skipped} for t in state.turns if t.answered][-5:]
    ask = next_field(state, focus)
    request = {"industry": state.base.industry, "confirmed": confirmed, "recent": recent,
               "skipped": list(state.skipped),
               "current": None if current is None else {"field": current.field, "question": current.question,
                                                         "skipped": current.skipped,
                                                         "words": _words_of(current)},
               "ask_next": ask, "focus": focus or None}
    if ask == "main_products" or (current and current.field == "main_products"):
        # The reply may itself name the first product, which changes what comes next.
        request["ask_next_once_products"] = next_field(state, None, [Value(field="main_products", text="产品")])
    # Keep original answers locally. Strip private spans from every outgoing string.
    def sanitize(obj):
        if isinstance(obj, str):
            if state.base.address:
                obj = obj.replace(state.base.address, "[已隐藏]")
            return scrub(obj)
        if isinstance(obj, list):
            return [sanitize(x) for x in obj]
        if isinstance(obj, dict):
            return {k: sanitize(v) for k, v in obj.items()}
        return obj
    return sanitize(request)


# --- program checks on one model reply -----------------------------------------------------


def _parse(raw: str) -> Reply:
    def unique(pairs):
        obj = dict(pairs)
        if len(pairs) != len(obj):
            raise ValueError("JSON 不能有重复键")
        return obj

    try:
        payload = json.loads(raw, object_pairs_hook=unique)
        if isinstance(payload, dict):
            # Small models echo request keys such as "repair"; unknown top-level keys carry
            # nothing the program could use, so they are dropped rather than refusing the reply.
            payload = {k: v for k, v in payload.items() if k in ("candidates", "question")}
        return Reply.model_validate(payload)
    except ValidationError:
        raise ValueError("只输出 candidates 和 question 两个键，按约定格式填写，不要输出其他内容") from None
    except (json.JSONDecodeError, RecursionError, TypeError):
        raise ValueError("输出不是符合约定结构的 JSON 对象") from None


_S_REF = re.compile(r"S\d+(?:\+S\d+)*")


def resolve_basis(basis: str, words: dict[str, str]) -> str:
    """Accept an S reference (S1, S2+S3) or a verbatim span of this turn's merchant words."""
    basis = re.sub(r"(?<=S[0-9])[,，]\s*(?=S[0-9])", "+", basis)
    basis = " ".join(basis.split()).strip("，。、；;：:！!？?“”\"‘’")
    if _S_REF.fullmatch(basis):
        keys = basis.split("+")
        if all(k in words for k in keys):
            return "".join(words[k] for k in keys)
        return ""
    for w in words.values():
        try:
            return locate(w, basis)
        except ValueError:
            continue
    return ""


def check_candidates(reply: Reply, state: Intake, words: dict[str, str], corpus: str) -> tuple[list[Value], list[str]]:
    values, notes = [], []
    live = [v for v in state.values if v.status in ("confirmed", "pending")]
    refused = [v for v in state.values if v.status in ("rejected", "superseded")]
    products = [v.text for v in live if v.field == "main_products" and v.status == "confirmed"]
    normalized = []
    for c in reply.candidates:
        if c.field == "main_products" and re.search(r"[、,，；;]", c.text):
            basis = resolve_basis(c.basis, words)
            pieces = [x.strip() for x in re.split(r"[、,，；;]", c.text) if x.strip()]
            if all(x in basis for x in pieces):
                normalized.extend(c.model_copy(update={"text": x}) for x in pieces)
                continue
        normalized.append(c)
    for c in normalized:
        if c.field not in MODEL_FIELDS:
            raise ValueError(f"候选字段只能是 {', '.join(MODEL_FIELDS)}，不能生成 {c.field or '空字段'}")
        text = " ".join(c.text.split())
        problem = ""
        needs_scope = False
        limit = TEXT_LIMITS[c.field]
        if not text or len(text) > limit:
            problem = f"候选内容为空或超过 {limit} 字，请只写一件事"
        elif "？" in text or "?" in text:
            problem = "候选不能是问题，只写商家这一轮说过的内容"
        basis = "" if problem else resolve_basis(c.basis, words)
        if not problem and (not _PUNCT.sub("", basis) or basis == "[已隐藏]"):
            problem = "依据不是商家原话，basis 填 current.words 的 S 编号（如 S1）"
        elif not problem and c.field == "main_products" and _PUNCT.sub("", text) not in _PUNCT.sub("", basis):
            problem = "主营产品名称要逐字来自商家原话，不要改写"
        elif not problem and (_SENSITIVE.search(text) or "[已隐藏]" in text or _RISK.search(text)):
            problem = "候选含敏感内容或未经核实的宣传承诺"
        elif not problem and not _digits_ok(text, basis):
            problem = "候选里有商家没说过的数字"
        elif not problem and any(_key(v.field, v.text) == _key(c.field, text) for v in [*live, *values]):
            problem = "与已有资料重复"
        elif not problem and any(_key(v.field, v.text) == _key(c.field, text) for v in refused):
            problem = "商家已经拒绝过这条内容"
        if not problem and c.applies_to and c.field not in SCOPED_FIELDS:
            c.applies_to = None
        if not problem and c.applies_to:
            owner = " ".join(c.applies_to.split())
            if len(owner) > 20 or not any(owner in w for w in [*words.values(), *products]):
                needs_scope = True
                c.applies_to = None
            else:
                c.applies_to = owner
                if any(p != owner and p in text for p in products):
                    needs_scope = True
                elif any(p != owner and p in basis for p in products) and owner not in basis:
                    problem = "依据涉及其他业务，不能套用到该业务"
        if not problem and c.replaces:
            old = next((v for v in state.values if v.id == c.replaces), None)
            if old is None or old.field != c.field or old.status != "confirmed":
                raise ValueError("replaces 只能指向 confirmed 里同一字段的 id，否则填 null")
        if not problem and re.search(r"不|没", basis) and not re.search(r"不|没|只|仅", text) and c.field != "main_products" and text not in re.split(r"[，、。；;！\n]", basis):
            problem = "原话存在否定或限制，请保留条件或请商家核对"
        if problem:
            notes.append(f"已丢弃候选「{text[:30]}」：{problem}")
            continue
        values.append(Value(field=c.field, text=text, basis=basis[:300], applies_to=c.applies_to or "",
                            replaces=c.replaces or "", needs_scope=needs_scope))
    return values, notes


def _key(field: str, text: str) -> tuple:
    return field, _PUNCT.sub("", text)


def check_question(q: Question | None, state: Intake, corpus: str, focus: str | None,
                   proposed: list[Value]) -> tuple[Turn | None, list[str]]:
    notes = []
    if q is None:
        if focus and focus not in state.skipped:
            raise ValueError(f"商家指定补充 {focus}，请针对它提问")
        if not state.turns and not proposed and "main_products" not in state.skipped and not state.values:
            raise ValueError("商家还没有任何主营产品，不能结束，请先问主营产品")
        return None, notes
    if q.field not in MODEL_FIELDS:
        raise ValueError(f"问题字段只能是 {', '.join(MODEL_FIELDS)}")
    if focus and q.field != focus:
        raise ValueError(f"商家指定补充 {focus}，这一题只能问这个字段")
    if q.field in state.skipped:
        raise ValueError(f"字段 {q.field} 商家已经跳过，不要再问，换一个方向或结束")
    asked = {t.field for t in state.turns if t.question}
    if not focus and q.field in asked:
        raise ValueError(f"字段 {q.field} 已经问过，请换一个没问过的字段，或写 null 结束")
    text = " ".join(q.text.split())
    if not 2 <= len(text) <= 60:
        raise ValueError("问题要是一句 2 到 60 字的话")
    if text.count("?") + text.count("？") > 1 or re.search(r"还是.*还是|、.*还是", text):
        raise ValueError("一张卡只问一件事：请只保留一个问题，不要在一句话里问两件事")
    if _SENSITIVE.search(text) or _RISK.search(text):
        raise ValueError("问题不要涉及联系方式、地址，也不要预设成绩、承诺或排名")
    if _JARGON.search(text):
        raise ValueError("问题要用商家熟悉的日常说法，不用营销术语")
    if not focus and _similar(text, [t.question for t in state.turns if t.question]):
        raise ValueError("这个问题已经问过了，请换一个没问过的方向，或写 null 结束")
    if not _digits_ok(text, corpus):
        raise ValueError("问题里不要出现商家没说过的数字")
    choices = []
    if len(q.choices) > MAX_CHOICES:
        raise ValueError("选项太多，请合并重复项或分组提问，不要遗漏业务")
    for raw in q.choices:
        c = " ".join(str(raw).split())
        if not 1 <= len(c) <= 20:
            notes.append(f"已丢弃过长或为空的选项「{c[:20]}」")
            continue
        if _PROGRAM_CHOICES.search(c):
            continue
        if _SENSITIVE.search(c) or _RISK.search(c) or re.search(r"行业领先|专业权威|经验丰富|高端精品|服务贴心", c):
            notes.append(f"已丢弃不合适的选项「{c}」")
            continue
        if q.field != "average_order_value" and not _digits_ok(c, corpus):
            notes.append(f"已丢弃含未知数字的选项「{c}」")
            continue
        if c not in choices:
            choices.append(c)
    if len(choices) < 2:
        raise ValueError("选项不足两个有效项：请给出同一层级、互不重叠的 3 到 6 个中性选项，"
                         "不要带商家没说过的数字、成绩或“其他”")
    turn = Turn(n=len(state.turns) + 1, field=q.field, question=text, choices=choices,
                multiple=bool(q.multiple), why=" ".join(q.why.split())[:200])
    return turn, notes


# --- one advance: at most one request plus one repair -------------------------------------


def remaining_fields(state: Intake) -> list[str]:
    answered = {t.field for t in state.turns if t.question and t.answered}
    return [key for key in MODEL_FIELDS if key not in answered and key not in state.skipped]


def advance(state: Intake, client: ModelClient, *, focus: str | None = None) -> Intake:
    state = _generate(state, client, focus=focus)
    remaining = remaining_fields(state)
    if state.open_turn or focus or not remaining:
        return state
    # A failed extraction must be retried with the original answer still attached.
    if state.error and (not state.turns or not state.turns[-1].processed):
        return state
    last = state.turns[-1] if state.turns and state.turns[-1].answered else None
    request = request_for(state, last, None)
    request.update(remaining=remaining, question_only=True, repair=state.error[:300])
    payload = json.dumps(request, ensure_ascii=False)
    state.finished = False
    try:
        reply = client.complete(PROMPT, payload)
        parsed = _parse(reply.content)
        turn, notes = check_question(parsed.question, state, payload, None, [])
        if not turn or not turn.choices:
            raise ValueError("请为未问字段生成问题和选项")
    except (ModelError, ValueError) as exc:
        state.error = f"还有 {len(remaining)} 项没问，回答已保存。{exc}"[:400]
        return state
    turn.notes = notes
    turn.raw = reply.content[:12000]
    turn.model = reply.model or state.model
    turn.calls = 1
    state.turns.append(turn)
    state.error = ""
    return state


def _generate(state: Intake, client: ModelClient, *, focus: str | None = None) -> Intake:
    """Process the merchant's latest answer, then store the next open question or finish."""
    current = state.turns[-1] if state.turns and state.turns[-1].answered and not state.turns[-1].processed else None
    request = request_for(state, current, focus)
    request["remaining"] = remaining_fields(state)
    words = (request.get("current") or {}).get("words", {})
    corpus = json.dumps(request, ensure_ascii=False)
    state.error = ""
    if current is not None:
        current.processed = True
    error, raw, repairs, kept = "", "", [], ([], [])
    selected_products = []
    if current is not None and current.field == "main_products" and not current.text.strip() and not current.skipped:
        selected_products = [Value(field="main_products", text=w, basis=w, source="user") for w in current.selected
                             if not _SENSITIVE.search(w) and not _RISK.search(w)
                             and not any(_key(v.field,v.text)==_key("main_products",w) for v in state.values)]
    for attempt in (1, 2):
        payload = {**request, "repair": error, "retained_candidates": [{"field":v.field,"text":v.text} for v in kept[0]]} if attempt == 2 else request
        started = time.perf_counter()
        try:
            reply = client.complete(PROMPT, json.dumps(payload, ensure_ascii=False))
        except ModelError as exc:
            state.error = str(exc)
            if current is None:
                state.turns.append(Turn(n=len(state.turns) + 1, error=str(exc), calls=attempt,
                                       processed=True, model=state.model))
            else:
                current.error = str(exc)
                current.processed = False
            state.finished = False
            return state
        latency = round((time.perf_counter() - started) * 1000)
        raw = reply.content
        state.model = reply.model or getattr(client, "model", "") or state.model
        values, notes = [], []
        try:
            parsed = _parse(raw)
            values, notes = check_candidates(parsed, state, words, corpus)
        except ValueError as exc:
            error, question = str(exc)[:300], None
            repairs.append(error)
            continue
        # A repair may correct only the question. Retain grounded candidates from
        # the first valid response and merge new candidates rather than dropping facts.
        previous, previous_notes = kept
        if selected_products and not any(v.field=="main_products" for v in [*previous,*values]):
            values.extend(selected_products)
        seen = {_key(v.field, v.text) for v in previous}
        values = [*previous, *(v for v in values if _key(v.field, v.text) not in seen)]
        notes = list(dict.fromkeys([*previous_notes, *notes]))
        kept = (values, notes)
        try:
            if not focus and not request["remaining"]:
                question, q_notes = None, []
            else:
                question, q_notes = check_question(parsed.question, state, corpus, focus, values)
            notes = [*notes, *q_notes]
            error = ""
        except ValueError as exc:
            question = None
            error = str(exc)[:300]
            repairs.append(error)
            if attempt == 1:
                continue
        for v in values:
            state.values.append(v)
        holder = current if current is not None else question
        if holder is None and values:
            # Nothing left to ask, yet earlier words yielded candidates worth confirming.
            holder = question = Turn(n=len(state.turns) + 1, processed=True, notes=["没有新的问题，只整理了已有回答里的内容"])
        if holder is not None:
            holder.candidates.extend(v.id for v in values)
            holder.notes = notes
            holder.repairs = repairs
            holder.raw = raw[:12000]
            holder.model = state.model
            holder.calls = attempt
            holder.latency_ms = latency
        if error:
            # Candidates were usable twice; only the next question failed. Keep the
            # candidates and let the merchant retry or continue by hand.
            if holder is not None:
                holder.error = error
            state.error = f"模型没有给出可用的下一个问题（{error}）。已整理的内容可以照常确认，请重试或手动填写。"
            state.finished = False
            return state
        if question is not None:
            state.turns.append(question)
            state.finished = False
        else:
            state.finished = True
        return state
    # Preserve candidates from any structurally valid attempt even when repair fails.
    if not kept[0] and selected_products:
        kept = (selected_products, kept[1])
    if kept[0]:
        state.values.extend(kept[0])
        if current is not None:
            current.candidates.extend(v.id for v in kept[0])
            current.notes = kept[1]
    # Two invalid replies: keep everything confirmed, let the merchant continue by hand.
    if current is not None:
        current.error, current.repairs = error, repairs
        current.raw, current.calls = raw[:12000], 2
        current.processed = False
    else:
        state.turns.append(Turn(n=len(state.turns) + 1, error=error, raw=raw[:12000], calls=2,
                                repairs=repairs, processed=True, model=state.model))
    state.error = f"模型没有给出可用的结果（{error}）。已确认的资料不受影响，可以重试或手动填写。"
    return state


# --- merchant actions: the only way to confirm, remove or allow writing ---------------------


def create(base: dict) -> Intake:
    state = Intake(base=_base(base))
    hints = scrub(state.base.hints).strip()
    if hints:
        state.turns.append(Turn(n=1, text=hints, notes=["经营线索已作为商家原话处理"]))
    return state


def _base(data: dict) -> Base:
    fields = {}
    for key in ("name", "industry", "address", "address_note", "hints"):
        if key in data:
            limit = {"name": 100, "industry": 100, "address": 200, "address_note": 200, "hints": 3000}[key]
            fields[key] = clean(data[key], limit) if str(data[key]).strip() else ""
    if data.get("industry_source"):
        if data["industry_source"] not in ("classified", "custom"):
            raise ValueError("行业来源无效。")
        fields["industry_source"] = data["industry_source"]
    elif "industry" in fields and fields["industry"]:
        fields["industry_source"] = "custom"
    return Base(**fields)


def save_base(state: Intake, data: dict) -> Intake:
    new = _base(data)
    if "industry" in data and new.industry != state.base.industry:
        state.shared = [k for k in state.shared if k != "industry"]
        state.base.industry = new.industry
        state.base.industry_source = new.industry_source or "custom"
    if "name" in data:
        if state.base.name != new.name:
            state.shared = [k for k in state.shared if k != "name"]
        state.base.name = new.name
    if "address" in data:
        if state.base.address != new.address:
            state.shared = [k for k in state.shared if k != "company_address"]
        state.base.address = new.address
    if "address_note" in data:
        state.base.address_note = new.address_note
    return state


def missing_base(state: Intake) -> list[str]:
    return missing_base_fields(state.base)


def answer(state: Intake, client: ModelClient, *, selected=None, text="", skip=False) -> Intake:
    record_answer(state, selected=selected, text=text, skip=skip)
    return advance(state, client)


def record_answer(state: Intake, *, selected=None, text="", skip=False) -> None:
    turn = state.open_turn
    if turn is None:
        raise ValueError("当前没有等待回答的问题。")
    chosen = [clean(s, 40) for s in dict.fromkeys(selected or [])]
    if not turn.multiple and len(chosen) > 1:
        raise ValueError("本题只能选择一项。")
    if any(c not in turn.choices for c in chosen):
        raise ValueError("只能选择本题给出的选项，其他内容请直接填写。")
    typed = clean(text, 3000) if text.strip() else ""
    if skip and not chosen and not typed:
        turn.skipped = True
        if turn.field and turn.field in MODEL_FIELDS and turn.field not in state.skipped:
            state.skipped.append(turn.field)
    elif not chosen and not typed:
        raise ValueError("请点选、填写内容，或选择跳过。")
    turn.selected, turn.text = chosen, typed



def skip(state: Intake, client: ModelClient) -> Intake:
    return answer(state, client, skip=True)


def ask(state: Intake, client: ModelClient, field: str) -> Intake:
    if field not in MODEL_FIELDS:
        raise ValueError("只能就主营产品、品牌特点、特点详情、客单价、客户类型、品牌定位继续提问。")
    if state.open_turn is not None:
        raise ValueError("请先回答或跳过当前的问题。")
    if field in state.skipped:
        state.skipped.remove(field)
    state.finished = False
    return advance(state, client, focus=field)


def retry(state: Intake, client: ModelClient) -> Intake:
    if state.open_turn is not None:
        raise ValueError("请先回答或跳过当前的问题。")
    return advance(state, client)


def _find(state: Intake, vid: str) -> Value:
    v = next((v for v in state.values if v.id == vid), None)
    if v is None:
        raise ValueError("找不到这条资料。")
    return v


def _apply_replacement(state: Intake, v: Value) -> None:
    if v.replaces:
        old = _find(state, v.replaces)
        if old.status == "confirmed":
            old.status = "superseded"


def confirm(state: Intake, vid: str) -> Intake:
    v = _find(state, vid)
    if v.status != "pending":
        raise ValueError("只有待确认的候选可以确认。")
    state.shared = [k for k in state.shared if k != v.field]
    if v.needs_scope:
        raise ValueError("请先修改并核对适用范围。")
    v.status = "confirmed"
    _apply_replacement(state, v)
    return state


def reject(state: Intake, vid: str) -> Intake:
    v = _find(state, vid)
    if v.status != "pending":
        raise ValueError("只有待确认的候选可以拒绝。")
    v.status = "rejected"
    return state


def remove(state: Intake, vid: str) -> Intake:
    v = _find(state, vid)
    if v.status == "pending":
        v.status = "rejected"
    elif v.status == "confirmed":
        v.status = "superseded"
        state.shared = [k for k in state.shared if k != v.field]
    else:
        raise ValueError("这条资料已经不在当前结果里。")
    return state


def edit(state: Intake, vid: str, text: str, applies_to: str | None = None, field: str | None = None) -> Intake:
    v = _find(state, vid)
    if v.status not in ("pending", "confirmed"):
        raise ValueError("只能修改待确认或已确认的资料。")
    text = clean(text, 300)
    if field is not None and field not in MODEL_FIELDS:
        raise ValueError("字段无效。")
    problem = check_value(field or v.field, text)
    if problem:
        raise ValueError(problem)
    state.shared = [k for k in state.shared if k != v.field]
    if field and field != v.field:
        state.shared = [k for k in state.shared if k != field]
        v.replaces = ""
        v.field = field
    if applies_to is not None:
        v.applies_to = clean(applies_to, 40) if applies_to.strip() else ""
        v.needs_scope = False
    if v.needs_scope:
        raise ValueError("请核对适用范围。")
    v.basis = text
    v.text, v.edited, v.status = text, True, "confirmed"
    _apply_replacement(state, v)
    return state


def add(state: Intake, field: str, text: str, applies_to: str = "") -> Intake:
    if field not in MODEL_FIELDS:
        raise ValueError("这个字段请直接在基本信息里修改。")
    text = clean(text, 300)
    problem = check_value(field, text)
    if problem:
        raise ValueError(problem)
    applies_to = clean(applies_to, 40) if applies_to.strip() else ""
    v = Value(field=field, text=text, applies_to=applies_to, status="confirmed", source="user")
    state.shared = [k for k in state.shared if k != field]
    state.values.append(v)
    return state


def share(state: Intake, field: str, allowed: bool) -> Intake:
    if field not in LABELS:
        raise ValueError("字段无效。")
    if allowed and field not in state.shared:
        state.shared.append(field)
    if not allowed and field in state.shared:
        state.shared.remove(field)
    return state


def finish(state: Intake) -> Intake:
    if state.open_turn:
        state.open_turn.processed = True
    state.finished = True
    return state
