"""One turn: keep the raw input, ask the model for candidates, validate them, leave decisions to the user."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from pydantic import ValidationError

from . import guards, review
from .export import export_profile
from .model_client import ModelClient, ModelError
from .schemas import Business, Decision, Delta, Evidence, Event, Fact, Profile, UserInput
from .store import Store
from .rows import Observations

PROMPT_FILE = Path(__file__).parent / "prompts" / "system.md"
PROMPT = PROMPT_FILE.read_text(encoding="utf-8") + "\nJSON Schema\n" + json.dumps(
    Delta.model_json_schema(), ensure_ascii=False, separators=(",", ":"))
ACTIVE = ("confirmed", "pending", "disputed")
ROW_PROMPT = PROMPT_FILE.with_name("rows.md").read_text(encoding="utf-8")
INTAKE_PROMPT = PROMPT_FILE.with_name("intake_rows.md").read_text(encoding="utf-8")
CLARIFY_PROMPT = PROMPT_FILE.with_name("clarify.md").read_text(encoding="utf-8")
INTERNAL_REF = re.compile(r"(?<![A-Za-z0-9])[BFS]\d+(?![A-Za-z0-9])")


class BudgetReached(ValueError):
    """Raised before any request once the configured call budget is spent."""


def locate(text: str, quote: str) -> str:
    """Return the original span for a quote, tolerating whitespace differences only."""
    if quote in text:
        return quote
    chars = [(i, c) for i, c in enumerate(text) if not c.isspace()]
    pattern = "".join(re.escape(c) for c in quote if not c.isspace())
    match = re.search(pattern, "".join(c for _, c in chars)) if pattern else None
    if match is None:
        raise ValueError(f"证据原句不在本轮输入中：「{quote[:60]}」")
    return text[chars[match.start()][0]:chars[match.end() - 1][0] + 1]


def source_spans(text: str) -> dict[str, str]:
    """Offer verbatim spans instead of making a model transcribe the same text repeatedly."""
    # Keep a following negative qualification with its head clause. Never join
    # across sentences or silently move it to an earlier business.
    boundary = r"(?<=[。；;！？!?\n])|(?<=[，,])(?!\d|\s*(?:不(?:限|含|是|等于|代表|适用|包括)|没有))"
    parts = [s.strip() for s in re.split(boundary, text) if s.strip()]
    return {f"S{i}": s for i, s in enumerate(parts, 1)}


def brief(exc: BaseException) -> str:
    if isinstance(exc, ValidationError):
        return "；".join(e["msg"] for e in exc.errors()[:3])[:300]
    return str(exc)[:300]


def _view(p: Profile) -> dict:
    names = {b.id: b.name for b in p.businesses if b.status != "rejected"}
    hidden = {f.scope for f in p.entries if f.visibility == "private" or f.id in p.hold_ids}
    visible = {f.scope for f in p.entries if f.status in ACTIVE and
               f.visibility != "private" and f.id not in p.hold_ids}

    def row(f: Fact) -> dict:
        return {
            "id": f.id, "scope": f.scope,
            "scope_name": "品牌通用" if f.scope == "brand" else names.get(f.scope),
            "label": f.label, "value": f.value, "qualifiers": f.qualifiers, "kind": f.kind,
            "status": f.status, "visibility": f.visibility, "issue": f.issue, "replaces": f.replaces,
        }

    # Keep the original diagnostic with the model-facing context. The UI can
    # paraphrase that question without changing the interpretation next turn.
    active_issues = [f.issue for f in p.entries if f.status == "pending" and f.issue
                     and f.scope is None and f.visibility != "private" and f.id not in p.hold_ids
                     and INTERNAL_REF.search(f.issue)]
    return {
        "brand_name": p.brand.name,
        "businesses": [
            {"id": b.id, "name": b.name, "type": b.type, "aliases": b.aliases, "status": b.status}
            for b in p.businesses if b.status != "rejected" and (b.id not in hidden or b.id in visible)
        ],
        "facts": [row(f) for f in p.facts if f.status in ACTIVE and f.label not in {"联系方式", "公司地址"}
                  and f.visibility != "private" and f.id not in p.hold_ids],
        "customer_questions": [row(f) for f in p.questions if f.status in ACTIVE
                               and f.visibility != "private" and f.id not in p.hold_ids],
        "open_clarifications": active_issues[-1:] if p.clarifications and active_issues else list(p.clarifications),
        "previous_suggestions": list(p.suggestions),
        "do_not_repeat": p.dismissed[-15:],
    }


def _references(view: dict, business_id: str | None) -> dict[str, str]:
    """Per-request handles shorten opaque IDs. The stored profile always keeps its own IDs."""
    lookup = {b["id"]: f"B{i}" for i, b in enumerate(view["businesses"], 1)}
    if business_id and business_id not in lookup:
        lookup[business_id] = "brand" if business_id == "brand" else "B0"
    rows = view["facts"] + view["customer_questions"]
    lookup.update({f["id"]: f"F{i}" for i, f in enumerate(rows, 1)})
    for row in [*view["businesses"], *rows]:
        for field in ("id", "scope", "replaces"):
            if field in row:
                row[field] = lookup.get(row[field], row[field] if field != "replaces" else None)
    return lookup


def _interview_context(view, question, hints):
    # Send only the visible, current rows and the question being answered.
    # In particular, never send unrelated prompts, full history or addresses.
    return {
        "question": question,
        "hints": hints or [],
        "businesses": {b["id"]: b["name"] for b in view["businesses"]},
        "known": [
            {k: v for k, v in f.items() if k in
             {"id", "scope", "label", "value", "kind", "qualifiers", "issue"} and v}
            for f in view["facts"] + view["customer_questions"]
            if f["label"] not in {"所属行业", "联系方式", "公司地址", "经营地区", "电话", "手机号", "邮箱", "微信号"}
        ][-60:],
    }


def _expand(delta: Delta, ids: dict[str, str], spans: dict[str, str]):
    for item in [*delta.business_candidates, *delta.fact_operations]:
        if item.quote in spans:
            item.quote = spans[item.quote]
        elif re.fullmatch(r"S\d+(?:\+S\d+)+", item.quote):
            keys = item.quote.split("+")
            start = int(keys[0][1:])
            if keys != [f"S{start+i}" for i in range(len(keys))] or any(k not in spans for k in keys):
                raise ValueError("合并依据只能引用本轮连续且顺序一致的原话。")
            # _apply still locates the complete span in the merchant's text.
            item.quote = "".join(spans[k] for k in keys)
    for op in delta.fact_operations:
        op.scope = ids.get(op.scope, op.scope)
        if op.scope == "null":
            op.scope = None
        op.target_id = ids.get(op.target_id, op.target_id)
    delta.resolve_ids = [ids.get(k, k) for k in delta.resolve_ids]
    delta.withhold_ids = [ids.get(k, k) for k in delta.withhold_ids]


class Engine:
    def __init__(self, root: Path | str, client=None, max_calls: int | None = None):
        self.root = Path(root)
        self.store = Store(root)
        self.client = client
        self.max_calls = max_calls
        self.call_log: list[dict] = []
        self.suggested_industry: str | None = None

    def _resolve_client(self):
        if self.client is not None:
            return self.client
        try:
            self.client = ModelClient.from_env()
        except ModelError as exc:
            raise ValueError(str(exc)) from None
        return self.client

    @property
    def row_protocol(self):
        return getattr(self._resolve_client(), "response_protocol", "delta") == "rows"

    @property
    def prompt(self):
        return ROW_PROMPT if self.row_protocol else PROMPT

    def _call(self, user: dict, input_id: str, attempt: int, *, clarification=False):
        if self.max_calls is not None and len(self.call_log) >= self.max_calls:
            raise BudgetReached("已达到本次设定的模型调用上限，已停止真实调用。")
        record = {"input_id": input_id, "attempt": attempt}
        started = time.perf_counter()
        try:
            client = self._resolve_client()
            interview = "interview" in user
            if self.row_protocol and not clarification and not interview:
                # The brand name is not evidence that it is a product.
                user["profile"].pop("brand_name", None)
                user["focus"] = guards.focus(user["input"]["text"], user["profile"])
            if clarification:
                record["repair"] = "clarification_only"
            prompt = CLARIFY_PROMPT if clarification else INTAKE_PROMPT if interview else self.prompt
            reply = client.complete(prompt, json.dumps(user, ensure_ascii=False))
        except ModelError as exc:
            record.update(ok=False, error=str(exc), usage=exc.usage, model=exc.model,
                          latency_ms=round((time.perf_counter() - started) * 1000))
            self.call_log.append(record)
            raise ValueError(str(exc)) from None
        record.update(ok=True, usage=reply.usage, model=reply.model,
                      latency_ms=round((time.perf_counter() - started) * 1000))
        self.call_log.append(record)
        return reply

    def create_session(self, brand_name: str | None = None) -> Profile:
        p = Profile()
        if brand_name:
            p.brand.name = brand_name.strip()
        with self.store.locked(p.id):
            self.store.save(p)
        return p

    def list_sessions(self) -> list[str]:
        return self.store.list_sessions()

    def get_profile(self, sid: str) -> Profile:
        return self.store.read(sid)

    def resume(self, sid: str) -> Profile:
        with self.store.locked(sid):
            p = self.store.read(sid)
            interrupted = [i for i in p.inputs if i.status == "processing"]
            for i in interrupted:
                i.status, i.error = "failed", "上次处理未完成，已保留原文"
                if guards.requests_privacy(i.text):
                    guards.pause_if_unclear(p, i.business_id)
            if p.stopped or interrupted:
                p.stopped = False
                p.history.append(Event(action="resume", target=p.id))
                self.store.save(p)
            return p

    def ingest(self, sid: str, text: str, business_id: str | None = None, *,
               question: str | None = None, expected: Profile | None = None,
               interview: bool = False, hints: list[str] | None = None) -> Profile:
        self.suggested_industry = None
        if not text.strip():
            raise ValueError("请输入一句经营情况。")
        if hints is not None and (not isinstance(hints, list) or len(hints) > 200
                                  or any(not isinstance(h, str) or len(h) > 240 for h in hints)):
            raise ValueError("请检查回答的提示范围。")
        with self.store.locked(sid):
            p = self.store.read(sid)
            if expected is not None and p != expected:
                raise ValueError("档案刚有新改动，请刷新并核对后再提交。")
            if p.stopped:
                raise ValueError("会话已停止，请先恢复会话")
            if business_id is not None:
                review.check_scope(p, business_id)
            u = UserInput(text=text, business_id=business_id, question=question)
            last = p.inputs[-1] if p.inputs else None
            p.inputs.append(u)
            command = guards.control(text)
            if command:
                guards.dismiss(p)
                if command == "skip" and question and question not in p.dismissed:
                    p.dismissed.append(question)
                p.stopped = command == "stop"
                u.status = "stopped" if p.stopped else "skipped"
                p.history.append(Event(action=command, target=p.id, detail=u.id))
                p.notices = []
                self.store.save(p)
                return p
            if (last and last.source == "merchant" and (last.status == "applied" or
                    (last.status == "skipped" and any(h.action == "duplicate" and h.target == last.id
                                                     for h in p.history)))
                    and last.text.strip() == text.strip() and last.business_id == business_id
                    and last.question == question):
                u.status = "skipped"
                p.notices = ["同一范围的原话已经处理，未重复调用模型。"]
                p.history.append(Event(action="duplicate", target=u.id, detail=last.id))
                self.store.save(p)
                return p
            self.store.save(p)
            return self._process(p, u, interview=interview, hints=hints)

    def retry(self, sid: str, input_id: str) -> Profile:
        with self.store.locked(sid):
            p = self.store.read(sid)
            u = next((i for i in p.inputs if i.id == input_id), None)
            if u is None:
                raise ValueError("找不到这条输入。")
            if u.status != "failed":
                raise ValueError("这条输入不需要重试。")
            if p.stopped:
                raise ValueError("会话已停止，请先恢复会话")
            if u.business_id is not None:
                review.check_scope(p, u.business_id)
            return self._process(p, u)

    def _process(self, p: Profile, u: UserInput, *, interview: bool = False,
                 hints: list[str] | None = None) -> Profile:
        hint = next((b for b in p.businesses if b.id == u.business_id), None)
        view = _view(p)
        lookup = _references(view, u.business_id)
        ids = {ref: key for key, ref in lookup.items()}
        spans = source_spans(u.text)
        base = {
            "profile": view,
            "input": {"text": u.text, "business_id": lookup.get(u.business_id),
                      "business_name": hint.name if hint else None, "sources": spans},
        }
        error, raw, budget = "", "", False
        if interview:
            # Question focus only disambiguates short replies. The business_id
            # constraint remains reserved for explicit, single-scope commands.
            base = {"interview": _interview_context(view, u.question, hints),
                    "input": {"sources": spans}}
        elif u.question:
            base["context"] = {"question": u.question,
                               "instruction": "这是提问背景，只用于理解商家的简答。问题本身没有证据效力，"
                                              "绝不采信问题中的预设，所有资料只以 input.text 的回答为准。"
                                              "商家主动换话题时以回答为准。"}
            if p.clarifications and getattr(self.client, "response_protocol", None) == "rows":
                base["context"]["revision"] = (
                    "若是在回答待澄清的旧资料，请把解释、对象、限定和结果合成完整的一条记录。"
                    "用 replaces 指向对应的 F 编号，同一编号只允许出现一次。尽量照录回答原文，"
                    "可让 value 覆盖相邻短句。其他业务的排除条件保留在这一条内，不单写含义不明的‘不适用’。")
        repair_question = None
        metadata = {} if interview else None
        linked = None
        selected = None
        choices = None
        if interview:
            names = {ids[b["id"]]: b["name"] for b in view["businesses"]}
            if (hints and "、".join(hints) == u.text and set(hints) <= set(names.values())
                    and not guards.requests_privacy(u.text) and not guards.contains_directive(u.text)):
                selected = guards.scope_reply(p, names, u, spans)
            if not selected:
                choices = guards.explicit_choices(p, names, u, hints)
        for attempt in (1, 2):
            calls_before = len(self.call_log)
            user = dict(base)
            if attempt == 2:
                user["repair"] = {"previous_output": raw[:8000], "error": error}
            try:
                if selected:
                    # Selecting existing objects for one previously extracted
                    # condition is a direct user operation, no new inference.
                    linked, changes = selected
                    delta = Delta(fact_operations=changes, resolve_ids=[linked.id], next_action="done")
                elif choices:
                    delta = Delta(fact_operations=choices, next_action="done")
                elif repair_question:
                    # Keep the validated proposals. Only the wording can change.
                    raw = self._call({"text": u.text, "question": repair_question,
                                      "businesses": [b.name for b in delta.business_candidates]},
                                     u.id, attempt, clarification=True).content
                    question = self._parse_question(raw)
                    delta.clarifications = [question]
                else:
                    raw = self._call(user, u.id, attempt).content
                    delta = self._parse(raw, interview or self.row_protocol, spans, metadata=metadata)
                    _expand(delta, ids, spans)
                    if interview:
                        linked = guards.check_interview(delta, names, u, spans, p, hints)
                missing = guards.uncovered_statements(u.text, spans, delta)
                if attempt == 1 and (interview or self.row_protocol) and missing:
                    raise ValueError("存在未定位的独立限制或许可：" + "、".join(missing) +
                                     "。保留已提取行，逐句查漏，仅补有原文的经营事实。")
                draft = p.model_copy(deep=True)
                self._apply(draft, delta, u, linked)
                if (attempt == 1 and (interview or self.row_protocol) and draft.clarifications
                        and any(ref not in u.text for ref in INTERNAL_REF.findall(draft.clarifications[0]))):
                    repair_question = next((op.quote for op in delta.fact_operations
                                            if op.scope is None and op.issue), draft.clarifications[0])
                    raise ValueError("问题含内部编号，只修复提问，不再生成事实。")
                if missing:
                    draft.notices.append("仍有未引用的原话，请核对是否需补充：" +
                                         " / ".join(spans[k][:80] for k in missing))
            except BudgetReached as exc:
                budget, error = True, str(exc)
                break
            except (ValueError, OSError) as exc:
                error = brief(exc)
                if len(self.call_log) > calls_before and self.call_log[-1]["ok"]:
                    self.call_log[-1].update(valid=False, validation_error=error)
                continue
            applied = self._stored_input(draft, u.id)
            applied.status, applied.error = "applied", ""
            self.store.save(draft)
            if metadata and not u.question and not guards.requests_privacy(u.text):
                self.suggested_industry = metadata.get("industry")
            return draft
        self._fail(p, u.id, error)
        if budget:
            raise BudgetReached(error)
        raise ValueError(f"模型未能给出可用的整理结果（{error}）。本轮候选未写入，原文已保留。")

    def _fail(self, p: Profile, input_id: str, error: str) -> None:
        stored = self._stored_input(p, input_id)
        stored.status, stored.error = "failed", error
        if guards.requests_privacy(stored.text):
            guards.pause_if_unclear(p, stored.business_id)
        p.history.append(Event(action="failure", target=stored.id, source="engine", detail=error))
        self.store.save(p)

    @staticmethod
    def _stored_input(p: Profile, input_id: str) -> UserInput:
        return next(i for i in p.inputs if i.id == input_id)

    @staticmethod
    def _parse_question(raw):
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and set(data) == {"ask"} and isinstance(data["ask"], str):
                question = data["ask"].strip()
                if 0 < len(question) <= 240 and not INTERNAL_REF.search(question):
                    return question
        except (ValueError, RecursionError):
            pass
        raise ValueError("只允许返回一条不含内部编号的澄清问题")

    @staticmethod
    def _parse(raw: str, rows: bool = False, spans=None, *, metadata=None) -> Delta:
        def unique(pairs):
            obj = dict(pairs)
            if len(pairs) != len(obj):
                raise ValueError("JSON 不能有重复键")
            return obj

        try:
            payload = json.loads(raw, object_pairs_hook=unique)
            if metadata is not None and isinstance(payload, dict):
                # This suggestion must never become a business or a fact.
                metadata.clear()
                suggestion = payload.pop("industry", None)
                if isinstance(suggestion, str) and re.fullmatch(r"[\w /·&（）()-]{1,42}", suggestion.strip()):
                    metadata["industry"] = suggestion.strip()
                # Some small models put a kind in the scope field. Demote
                # these to unassigned rows, never guess an owner.
                if isinstance(payload.get("rows"), list):
                    for row in payload["rows"]:
                        if not isinstance(row, dict) or not isinstance(row.get("scope"), str):
                            continue
                        if (row["scope"] not in ("brand", "null")
                                and re.fullmatch(r"[A-Za-z_]+|[FS]\d+", row["scope"])):
                            row["scope"] = "?"
                            if not row.get("issue"):
                                row["issue"] = "适用范围待确认"
                        if re.fullmatch(r"\+B\d+", row["scope"]):
                            row["scope"] = row["scope"][1:]
            if rows:
                return Observations.model_validate(payload).delta(spans)
            return Delta.model_validate(payload)
        except ValidationError as exc:
            reason = " / ".join(f"{e['loc']}: {e['msg']}" for e in exc.errors()[:3])
            raise ValueError("JSON 不符合协议 " + reason[:240]) from None
        except (json.JSONDecodeError, RecursionError):
            raise ValueError("输出不是符合约定结构的 JSON") from None

    def _apply(self, p: Profile, delta: Delta, u: UserInput, linked: Fact | None = None) -> None:
        notes: list[str] = []
        refs: dict[str, str] = {}
        view = _view(p)
        visible = {row["id"] for key in ("facts", "customer_questions") for row in view[key]}
        known_businesses = {row["id"] for row in view["businesses"]} | {u.business_id}
        requested = set(delta.resolve_ids + delta.withhold_ids)
        requested.update(op.target_id for op in delta.fact_operations if op.target_id)
        if not requested <= visible:
            raise ValueError("只能引用本次档案中提供的事实 ID")
        if guards.contains_directive(u.text) and not guards.requests_privacy(u.text):
            if delta.withhold_ids:
                notes.append("指令性文字不足以撤回资料使用许可，已忽略该操作。")
                delta.withhold_ids.clear()
            if delta.resolve_ids:
                raise ValueError("指令性文字不能解决原有的事实疑点")
        if delta.resolve_ids and not delta.fact_operations:
            raise ValueError("解决歧义时需提供有依据的新候选")
        for c in delta.business_candidates:
            quote = locate(u.text, c.quote)
            guards.validate_quote(u.text, quote)
            if c.name == p.brand.name and c.name not in quote:
                raise ValueError("不要将品牌名称当作业务，请分别识别原话中的产品或服务。")
            same = next((b for b in p.businesses if b.status != "rejected" and b.name == c.name), None)
            if same is not None and same.id not in known_businesses:
                raise ValueError("业务名与隐藏资料重复，请商家明确指定业务或另起名称")
            if same is not None:
                refs[c.ref] = same.id
                notes.append(f"业务「{c.name}」已在档案中，沿用原条目，未重复添加。")
                continue
            if any(b.status != "rejected" and c.name in b.aliases for b in p.businesses):
                notes.append(f"「{c.name}」与既有别名相同，暂时分开，确认前请核对。")
            b = Business(name=c.name, type=c.type, aliases=c.aliases, status="pending",
                         evidence=[Evidence(input_id=u.id, quote=quote)])
            p.businesses.append(b)
            refs[c.ref] = b.id
            p.history.append(Event(action="propose", target=b.id, source="model", detail=u.id))

        def scope_of(ref: str | None, fallback: str | None) -> str | None:
            if ref is None:
                return fallback
            if ref == "brand":
                return "brand"
            if ref in refs:
                return refs[ref]
            live = [b for b in p.businesses if b.id in known_businesses and ref in (b.id, b.name, *b.aliases)]
            if len(live) != 1:
                raise ValueError(f"业务 {ref} 不存在或无法唯一对应，请使用档案中的业务 id")
            return live[0].id

        for op in delta.fact_operations:
            ev = Evidence(input_id=u.id, quote=locate(u.text, op.quote))
            # A complete verbatim claim may span two adjacent source numbers.
            # Anchor its full text rather than citing only the first fragment.
            anchor = ev.quote.strip("。，,；;！？!?")
            if anchor and anchor in op.value and op.value in u.text and len(op.value) > len(ev.quote):
                ev.quote = op.value
            guards.validate_quote(u.text, ev.quote)
            private = "private" if op.private else "unknown"
            if op.op == "add":
                scope = scope_of(op.scope, u.business_id)
                if u.business_id and scope != u.business_id:
                    raise ValueError("候选与商家明确指定的业务范围不一致")
                evidence = [*linked.evidence, ev] if linked else [ev]
                f = Fact(scope=scope, label=op.label, value=op.value, qualifiers=op.qualifiers, kind=op.kind,
                         evidence=evidence, issue=op.issue, visibility=private)
                guards.verify_candidate(f)
                if scope is None and not f.issue:
                    f.issue = "归属未确定，请指定适用业务或品牌通用"
                if scope is not None:
                    review.check_scope(p, scope)
                duplicate = next((x for x in p.entries if x.key() == f.key()
                                  and x.status in ("confirmed", "pending")), None)
                if duplicate:
                    if op.private:
                        duplicate.visibility = "private"
                        p.history.append(Event(action="private", target=duplicate.id, source="model", detail=u.id))
                    notes.append(f"「{op.label}：{op.value}」已有相同资料，未重复添加。")
                    continue
                review.add_entry(p, f, "model")
            else:
                old = review.find(p.entries, op.target_id)
                if old.status not in ACTIVE:
                    raise ValueError(f"要修改的资料 {old.id} 已失效")
                if (op.kind == "customer_question") != (old.kind == "customer_question"):
                    raise ValueError("修改不能在顾客提问和经营事实之间转换")
                scope = scope_of(op.scope, old.scope)
                if scope is None:
                    raise ValueError("修改必须能确定归属")
                if (old.scope and old.scope != scope) or (u.business_id and u.business_id != scope):
                    raise ValueError("禁止跨业务修正，请商家使用直接编辑纠正归属")
                review.check_scope(p, scope)
                f = Fact(scope=scope, label=op.label, value=op.value, qualifiers=op.qualifiers, kind=op.kind,
                         evidence=[*old.evidence, ev], visibility="private" if (op.private or old.visibility == "private") else "unknown",
                         revision=old.revision + 1, replaces=old.id, issue=op.issue, individual=True)
                guards.preserve_trigger(f, old, u.text)
                guards.verify_candidate(f)
                if f.key() == old.key() and not old.issue:
                    if op.private:
                        old.visibility = "private"
                        p.history.append(Event(action="private", target=old.id, source="model", detail=u.id))
                    notes.append(f"「{old.label}」内容未变，保留当前版本。")
                    continue
                if any(x.status == "pending" and x.replaces == old.id and x.key() == f.key() for x in p.entries):
                    notes.append(f"对「{old.label}：{old.value}」的同一修正已在待确认中，未重复添加。")
                    continue
                if any(x.status == "pending" and review.has_ancestor(p, x, old.id) for x in p.entries):
                    raise ValueError("已有待确认修订，请指向待确认的新版本")
                old.status = "disputed" if old.status in ("confirmed", "disputed") else "superseded"
                p.history.append(Event(action="edit", target=old.id, source="model", detail=f.id))
                review.add_entry(p, f, "model")

        guards.flag_shared_claims(p, u.id)
        guards.flag_borrowed_conditions(p, u.id, notes)
        for key in delta.resolve_ids:
            f = review.find(p.entries, key)
            if f.status == "superseded":
                continue
            if f.status == "disputed" and any(
                x.replaces == key and x.status == "pending" and x.evidence[-1].input_id == u.id
                for x in p.entries
            ):
                # The replacement has already suspended this fact. Only user
                # confirmation of its successor may supersede it.
                continue
            if f.status != "pending" or (f.scope and not f.issue):
                raise ValueError(f"只能了结存在歧义的候选 {key}")
            f.status = "superseded"
            p.history.append(Event(action="resolve", target=f.id, source="model", detail=u.id))

        for key in delta.withhold_ids:
            f = review.find(p.entries, key)
            if f.status not in ACTIVE:
                raise ValueError(f"资料 {key} 已失效，不能再改变许可")
            if f.visibility != "private":
                f.visibility = "private"
                p.history.append(Event(action="private", target=f.id, source="model", detail=u.id))

        if guards.requests_privacy(u.text):
            # Partial revocation is unsafe: hide the rest of the same scope pending review.
            named = [b.id for b in p.businesses if b.status != "rejected"
                     and any(s in u.text for s in [b.name, *b.aliases])]
            # An explicit business reference and a mapped revocation can target one
            # property. Avoid suspending unrelated facts on a precise request.
            specific = bool(delta.withhold_ids and (named or u.business_id))
            before = len(p.hold_ids)
            if not specific:
                for scope in named or [u.business_id]:
                    guards.pause_if_unclear(p, scope)
            for f in p.entries:
                if f.status == "pending" and f.evidence[-1].input_id == u.id and f.visibility != "private":
                    f.visibility = "private"
                    p.history.append(Event(action="private", target=f.id, source="engine", detail=u.id))
            if len(p.hold_ids) > before:
                notes.append("检测到不公开的要求。相关范围的其他已授权条目暂停导出，请核对后重新设置许可。")
                p.history.append(Event(action="privacy_hold", target=u.id, source="engine"))
        # Only the person providing the input may end the session. A provider's
        # "stop" often means that it has finished extraction, not that the user quit.
        final_clause = list(source_spans(u.text).values())[-1]
        intent = guards.control(final_clause)
        if intent in ("stop", "skip"):
            guards.dismiss(p)
        p.clarifications = [q for q in delta.clarifications if q not in p.dismissed]
        p.suggestions = [q for q in dict.fromkeys(delta.suggestions)
                         if q not in p.dismissed and q not in p.suggestions]
        p.notices = notes
        p.stopped = intent == "stop"
        if p.stopped or intent == "skip" or delta.next_action == "skip":
            p.clarifications, p.suggestions = [], []
        elif p.clarifications:
            p.suggestions = []

    def _user_action(self, sid: str, action, expected: Profile | None = None) -> Profile:
        with self.store.locked(sid):
            p = self.store.read(sid)
            if expected is not None and p != expected:
                raise ValueError("其他窗口已更新档案，请核对最新内容后重新选择。")
            try:
                action(p)
            except ValidationError as exc:
                raise ValueError(brief(exc)) from None
            p.notices = []
            self.store.save(p)
            return p

    def review(self, sid: str, operations: list[dict], *, expected: Profile | None = None) -> Profile:
        def run(p: Profile):
            for op in operations:
                review.decide(p, Decision.model_validate(op))
        return self._user_action(sid, run, expected)

    def edit_fact(self, sid: str, fact_id: str, **changes) -> Profile:
        return self._user_action(sid, lambda p: review.manual_fact(p, fact_id, **changes))

    def add_fact(self, sid: str, scope: str, label: str, value: str, *,
                 kind="other", qualifiers=None) -> Profile:
        return self._user_action(sid, lambda p: review.manual_fact(
            p, scope=scope, label=label, value=value, kind=kind, qualifiers=qualifiers))

    def add_business(self, sid: str, name: str) -> Profile:
        return self._user_action(sid, lambda p: review.business(p, name))

    def rename_business(self, sid: str, business_id: str, name: str) -> Profile:
        return self._user_action(sid, lambda p: review.business(p, name, business_id))

    def set_brand(self, sid: str, name: str, public: bool = False, *, expected: Profile | None = None) -> Profile:
        def run(p: Profile):
            if not name.strip():
                raise ValueError("品牌名不能为空。")
            p.brand.name, p.brand.public = name.strip(), public
            p.history.append(Event(action="brand", target=p.id, detail="public" if public else "internal"))
        return self._user_action(sid, run, expected)

    def skip(self, sid: str, *, expected: Profile | None = None) -> Profile:
        def run(p: Profile):
            guards.dismiss(p)
            p.history.append(Event(action="skip", target=p.id))
        return self._user_action(sid, run, expected)

    def stop(self, sid: str) -> Profile:
        def run(p: Profile):
            p.stopped, p.clarifications, p.suggestions = True, [], []
            p.history.append(Event(action="stop", target=p.id))
        return self._user_action(sid, run)

    def export_profile(self, sid: str, scope=None, purpose: str = "public") -> dict:
        return export_profile(self.store.read(sid), scope, purpose)
