"""The nine GEO brand fields: definitions, result view and GEO-compatible export."""
from __future__ import annotations

from typing import Literal
import re

from pydantic import Field

from .schemas import Record, Short

FieldKey = Literal["name", "industry", "company_address", "main_products", "brand_features",
                   "feature_details", "average_order_value", "target_customers", "brand_positioning"]

LABELS = {
    "name": "公司名称", "industry": "所属行业", "company_address": "公司地址",
    "main_products": "主营产品", "brand_features": "品牌特点", "feature_details": "特点详情",
    "average_order_value": "客单价", "target_customers": "客户类型", "brand_positioning": "品牌定位",
}
REQUIRED = ("name", "industry", "company_address", "main_products", "brand_features")
# Limits of the original GEO form (frontend/src/composables/useBrandForm.ts).
LIMITS = {"name": 100, "industry": 100, "company_address": 200, "main_products": 500,
          "brand_features": 1000, "feature_details": 3000, "average_order_value": 100,
          "target_customers": 500, "brand_positioning": 200}
# Filled by the merchant; the model never proposes these.
BASE_FIELDS = ("name", "industry", "company_address")
# Completed through confirmation cards.
MODEL_FIELDS = ("main_products", "brand_features", "feature_details", "average_order_value",
                "target_customers", "brand_positioning")
# Facts keys read by geo-agent backend/app/modules/article/agent_workflow.py.
FACTS_KEYS = {"name": "name", "industry": "industry", "company_address": "address",
              "main_products": "products", "brand_features": "features", "feature_details": "details",
              "average_order_value": "price", "target_customers": "target",
              "brand_positioning": "positioning"}


class Base(Record):
    name: str = Field(default="", max_length=100)
    industry: str = Field(default="", max_length=100)
    industry_source: Literal["classified", "custom", ""] = ""
    address: str = Field(default="", max_length=200)
    address_note: str = Field(default="", max_length=200)
    hints: str = Field(default="", max_length=3000)


def _join(values: list[str]) -> str:
    return "、".join(values)


def compose(key: FieldKey, texts: list[str]) -> str:
    if key in ("main_products", "brand_features", "target_customers"):
        return _join(texts)
    return "；".join(texts)


def base_text(base: Base, key: str) -> str:
    return base.address if key == "company_address" else getattr(base, key)


def missing_base(base: Base) -> list[str]:
    return [LABELS[k] for k in BASE_FIELDS if not base_text(base, k).strip()]


def result(state) -> dict:
    """Confirmed, pending and empty values per field. Pending values are never merged."""
    rows = []
    for key in LABELS:
        values = [v for v in state.values if v.field == key]
        confirmed = [(f"{v.applies_to}：{v.text}" if v.applies_to and v.applies_to not in v.text else v.text) for v in values if v.status == "confirmed"]
        pending = [{"id": v.id, "text": v.text, "applies_to": v.applies_to, "basis": v.basis, "needs_scope": v.needs_scope}
                   for v in values if v.status == "pending"]
        if key in BASE_FIELDS:
            text = base_text(state.base, key)
            status = "confirmed" if text else "empty"
        else:
            text = compose(key, confirmed)
            status = "pending" if not confirmed and pending else "confirmed" if confirmed else "empty"
        rows.append({"key": key, "label": LABELS[key], "required": key in REQUIRED,
                     "text": text, "status": status, "pending": pending,
                     "values": [{"id": v.id, "text": v.text, "applies_to": v.applies_to,
                                 "basis": v.basis, "source": v.source, "edited": v.edited}
                                for v in values if v.status == "confirmed"],
                     "shared": key in state.shared})
    return {"fields": rows, "missing_required": [r["label"] for r in rows if r["required"] and not r["text"]],
            "pending_count": sum(len(r["pending"]) for r in rows), "finished": state.finished}


def compat(state, *, shared_only=True) -> dict:
    """Nine strings under the original GEO keys, plus an honest compatibility check.

    shared_only keeps only fields the merchant allowed for writing. Values that were
    never confirmed are excluded in both modes."""
    view = result(state)
    fields, withheld = {}, []
    for row in view["fields"]:
        if shared_only and not row["shared"]:
            fields[row["key"]] = ""
            if row["text"]:
                withheld.append(row["key"])
            continue
        fields[row["key"]] = row["text"]
    issues = []
    for key, limit in LIMITS.items():
        if len(fields[key]) > limit:
            issues.append(f"{LABELS[key]}超过原表单上限 {limit} 字")
    features = fields["brand_features"].strip()
    tags = [x.strip() for x in features.split("、") if x.strip()]
    if len(tags) == 1 and len(tags[0]) <= 30 and not re.search(r"[，。；！？,.;!?：:]", tags[0]):
        issues.append("品牌特点至少选择 2 个标签")
    missing = [LABELS[k] for k in REQUIRED if not fields[k]]
    return {
        "schema": "geo-agent brand form (nine string fields)",
        "fields": fields,
        "facts_key_map": FACTS_KEYS,
        "compatible_with_geo_form": not issues and not missing,
        "missing_required": missing,
        "issues": issues,
        "withheld_fields": withheld,
        "unconfirmed_values_excluded": view["pending_count"],
        "note": "仅包含已确认且已允许用于写作的字段；未确认候选、已拒绝和已移除的旧值均不导出。",
    }


def check_value(key: FieldKey, text: str) -> str:
    text = text.strip()
    if not text:
        return "内容不能为空。"
    if len(text) > LIMITS[key]:
        return f"{LABELS[key]}不超过 {LIMITS[key]} 字。"
    return ""


def clean(text: str, limit: int) -> Short:
    # Collapse stray spaces but keep line breaks: pasted notes are reviewed line by line.
    text = "\n".join(" ".join(line.split()) for line in text.splitlines()).strip()
    if not text or len(text) > limit:
        raise ValueError(f"请输入不超过 {limit} 个字的内容。")
    return text
