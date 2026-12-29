"""Versioned local records and the strictly smaller set of allowed model operations."""
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


def uid(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:16]}"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
Kind = Literal["usual_practice", "rule", "case", "requirement", "result", "other", "customer_question"]
Status = Literal["pending", "confirmed", "disputed", "superseded", "rejected", "deleted"]
Visibility = Literal["unknown", "private", "public"]
Scope = Annotated[str, Field(pattern=r"^(brand|b_[a-f0-9]{16})$")]
Qualifiers = Annotated[dict[Short, Text], Field(max_length=32)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class AmapPoi(Record):
    """Optional private metadata for a merchant-selected address."""
    id: str = Field(default="", max_length=120)
    name: Short
    full_address: Short
    address: str = Field(default="", max_length=240)
    province: str = Field(default="", max_length=100)
    city: str = Field(default="", max_length=100)
    district: str = Field(default="", max_length=100)
    business_area: str = Field(default="", max_length=240)
    adcode: str = Field(default="", max_length=20)
    longitude: str = Field(default="", max_length=24)
    latitude: str = Field(default="", max_length=24)
    category: str = Field(default="", max_length=240)


class Brand(Record):
    id: str = Field(default_factory=lambda: uid("brand"))
    name: Short | None = None
    public: bool = False
    poi: AmapPoi | None = None


class UserInput(Record):
    id: str = Field(default_factory=lambda: uid("u"))
    text: str = Field(min_length=1, max_length=50000)
    source: Literal["manual", "merchant"] = "merchant"
    status: Literal["processing", "applied", "failed", "skipped", "stopped"] = "processing"
    business_id: str | None = None
    question: Short | None = None
    error: str = ""
    at: str = Field(default_factory=now)


class Evidence(Record):
    input_id: Short
    quote: Text


class Business(Record):
    id: str = Field(default_factory=lambda: uid("b"))
    name: Short
    type: Short | None = None
    aliases: list[Short] = Field(default_factory=list)
    status: Literal["pending", "confirmed", "rejected"] = "pending"
    evidence: list[Evidence] = Field(min_length=1)


class Fact(Record):
    id: str = Field(default_factory=lambda: uid("f"))
    scope: Scope | None
    label: Short
    value: Text
    qualifiers: Qualifiers = Field(default_factory=dict)
    kind: Kind = "other"
    evidence: list[Evidence] = Field(min_length=1)
    status: Status = "pending"
    visibility: Visibility = "unknown"
    revision: int = Field(default=1, ge=1)
    replaces: str | None = None
    issue: str = Field(default="", max_length=1000)
    # Require a separate decision for proposed corrections and risk-sensitive claims.
    individual: bool = False

    def key(self) -> tuple:
        return self.scope, self.label, self.value, self.kind, tuple(sorted(self.qualifiers.items()))


class Event(Record):
    action: Short
    target: Short
    source: str = "user"
    detail: str = ""
    at: str = Field(default_factory=now)


class Profile(Record):
    schema_version: Literal["1.0"] = "1.0"
    id: str = Field(default_factory=lambda: uid("s"), pattern=r"^s_[0-9a-f]{16}$")
    brand: Brand = Field(default_factory=Brand)
    businesses: list[Business] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    questions: list[Fact] = Field(default_factory=list)
    inputs: list[UserInput] = Field(default_factory=list)
    history: list[Event] = Field(default_factory=list)
    clarifications: list[Text] = Field(default_factory=list, max_length=1)
    suggestions: list[Text] = Field(default_factory=list, max_length=3)
    dismissed: list[str] = Field(default_factory=list)
    hold_ids: list[Short] = Field(default_factory=list)
    notices: list[str] = Field(default_factory=list)
    stopped: bool = False

    @property
    def entries(self) -> list[Fact]:
        return self.facts + self.questions

    @model_validator(mode="after")
    def check_relations(self):
        rows = [*self.inputs, *self.businesses, *self.entries]
        if len({r.id for r in rows}) != len(rows):
            raise ValueError("重复的内部 ID")
        sources = {u.id: u.text for u in self.inputs}
        businesses = {b.id: b.status for b in self.businesses}
        facts = {f.id: f for f in self.entries}
        for item in [*self.businesses, *self.entries]:
            for ev in item.evidence:
                if ev.input_id not in sources or ev.quote not in sources[ev.input_id]:
                    raise ValueError("证据无法定位")
        for item in self.inputs:
            if item.business_id not in (None, "brand") and item.business_id not in businesses:
                raise ValueError("输入的业务不存在")
        questions = {q.id for q in self.questions}
        for f in self.entries:
            if f.scope not in ("brand", None) and f.scope not in businesses:
                raise ValueError("事实的业务不存在")
            if f.status == "confirmed" and (
                f.issue or (f.scope != "brand" and businesses.get(f.scope) != "confirmed")
            ):
                raise ValueError("已确认事实必须有明确且已确认的归属")
            if f.replaces is not None:
                old = facts.get(f.replaces)
                if old is None or f.revision != old.revision + 1:
                    raise ValueError("修改链异常")
            if (f.kind == "customer_question") != (f.id in questions):
                raise ValueError("顾客问题和经营事实必须分开")
        if not set(self.hold_ids) <= facts.keys():
            raise ValueError("暂停公开的资料不存在")
        return self


class CandidateBusiness(Record):
    ref: str = Field(pattern=r"^tmp[1-9][0-9]{0,3}$")
    name: Short
    type: Short | None = None
    aliases: list[Short] = Field(default_factory=list, max_length=12)
    quote: Text


class PendingChange(Record):
    op: Literal["add", "correct", "supplement"]
    target_id: Short | None = None
    scope: Short | None
    label: Short
    value: Text
    qualifiers: Qualifiers = Field(default_factory=dict)
    kind: Kind
    quote: Text
    issue: str = Field(default="", max_length=1000)
    private: bool = False

    @model_validator(mode="after")
    def target(self):
        if (self.op == "add") != (self.target_id is None):
            raise ValueError("新增不得指定旧 ID，修改必须指向原事实")
        return self


class Delta(Record):
    business_candidates: list[CandidateBusiness] = Field(default_factory=list, max_length=40)
    fact_operations: list[PendingChange] = Field(default_factory=list, max_length=120)
    resolve_ids: list[Short] = Field(default_factory=list, max_length=50)
    withhold_ids: list[Short] = Field(default_factory=list, max_length=120)
    clarifications: list[Text] = Field(default_factory=list, max_length=1)
    suggestions: list[Text] = Field(default_factory=list, max_length=3)
    next_action: Literal["clarify", "suggest", "done", "skip", "stop"]

    @model_validator(mode="after")
    def sensible(self):
        if self.next_action == "clarify" and not self.clarifications:
            raise ValueError("clarify 缺少澄清说明")
        if self.next_action == "suggest" and not self.suggestions:
            raise ValueError("suggest 缺少方向")
        if len({b.ref for b in self.business_candidates}) != len(self.business_candidates):
            raise ValueError("本轮临时业务 ID 重复")
        targets = [op.target_id for op in self.fact_operations if op.target_id]
        if len(targets) != len(set(targets)):
            raise ValueError("一轮只能对同一条事实提出一个完整修订")
        return self


class Decision(Record):
    action: Literal["confirm", "reject", "delete", "public", "private", "unknown"]
    id: Short
