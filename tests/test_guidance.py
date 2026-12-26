"""Offline checks only. Web guidance must never grant permissions or create facts."""
import json

import pytest

from brand_intake.engine import Engine
from brand_intake.guidance import PROMPT, suggest
from brand_intake.model_client import ModelError, ModelReply


class Replies:
    model = "offline"

    def __init__(self, *responses):
        self.sent = []
        self.responses = iter(responses)

    def complete(self, system, user):
        assert system == PROMPT
        self.sent.append(json.loads(user))
        return ModelReply(json.dumps(next(self.responses), ensure_ascii=False),
                          usage={"total_tokens": 10}, model=self.model)


def example(**kwargs):
    return {"scope": "B1", "question": "预约调试前，客人需要先准备什么？",
            "hints": ["上次接单", "容易漏带的东西"], "why": "让客人少跑一趟。", **kwargs}


def test_context_is_scoped_and_suggestions_never_modify_the_saved_profile(tmp_path):
    e = Engine(tmp_path)
    p = e.create_session("海角工作间")
    first = e.add_business(p.id, "维修").businesses[0]
    second = e.add_business(p.id, "调试").businesses[1]
    p = e.add_fact(p.id, first.id, "时间", "周末")
    p = e.add_fact(p.id, second.id, "方式", "提前预约")
    p = e.add_fact(p.id, "brand", "电话", "13300000000")
    p = e.review(p.id, [{"action": "private", "id": p.facts[-1].id}])
    p = e.add_fact(p.id, second.id, "备注", "此行已拒绝")
    p = e.review(p.id, [{"action": "reject", "id": p.facts[-1].id}])
    with e.store.locked(p.id):
        p.inputs[-3].question = "能当天直接去调试吗？"
        p.inputs[-2].question = "请核实电话。"
        e.store.save(p)
    before = p.model_dump()
    client = Replies(example(scope="B9"), example())
    result = suggest(client, p, scope=second.id, focus="接单前的准备")
    assert result["scope"] == second.id
    assert result["usage"]["total_tokens"] == 20
    sent = json.dumps(client.sent, ensure_ascii=False)
    assert "调试" in sent and "提前预约" in sent and "接单前的准备" in sent
    assert "能当天直接去调试吗？" in sent and "请核实电话" not in sent
    for item in ("13300000000", "周末", "维修", "此行已拒绝", first.id, second.id, "evidence", "inputs"):
        assert item not in sent
    assert p.model_dump() == before == e.get_profile(p.id).model_dump()


def test_skip_ignored_by_model_is_repaired_once(tmp_path):
    e = Engine(tmp_path)
    p = e.add_business(e.create_session().id, "调试")
    client = Replies(example(), example(question="客人拿到调试结果后经常问到什么？"))
    result = suggest(client, p, skipped=["请问预约调试前客人需要先准备什么?"])
    assert len(client.sent) == 2 and "repair" in client.sent[1]
    assert result["question"].startswith("客人拿到")
    assert result["scope"] == p.businesses[0].id


def test_blank_profile_allows_discovery_and_rejects_model_side_effects(tmp_path):
    p = Engine(tmp_path).create_session()
    client = Replies(example(scope=None, question="能说说最近做过的一单吗？"))
    assert suggest(client, p, scope="")["scope"] is None
    bad = Replies({"question": "机密内容", "facts": [{"visibility": "public"}]}, {"question": ""})
    with pytest.raises(ModelError) as error:
        suggest(bad, p)
    assert len(bad.sent) == 2 and error.value.usage["total_tokens"] == 20
    assert "机密内容" not in str(error.value) + json.dumps(bad.sent, ensure_ascii=False)


def test_private_business_not_suggested_or_disclosed(tmp_path):
    e = Engine(tmp_path)
    p = e.add_business(e.create_session().id, "内部项目")
    p = e.add_fact(p.id, p.businesses[0].id, "金额", "折扣报价")
    p = e.review(p.id, [{"action": "private", "id": p.facts[0].id}])
    p = e.add_fact(p.id, "brand", "服务方式", "提前预约")
    client = Replies({"question": "", "scope": None, "hints": [], "why": ""})
    assert suggest(client, p, skipped=["内部项目的折扣报价是多少？"])["question"] == ""
    assert "内部项目" not in json.dumps(client.sent, ensure_ascii=False)
    with pytest.raises(ValueError):
        suggest(client, p, p.businesses[0].id)
    with pytest.raises(ValueError):
        suggest(client, p, focus="折扣报价")
    assert len(client.sent) == 1
