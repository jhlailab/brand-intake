"""Read-only interview decisions using offline responses, with no external model."""
import json

from brand_intake.interview import DETAIL, OPENING, PROMPT, propose
from brand_intake.model_client import ModelReply
from brand_intake.schemas import Business, Evidence, Fact, Profile, UserInput


class Replies:
    model = "offline"
    prompt = PROMPT

    def __init__(self, *answers):
        self.answers = iter(answers)
        self.sent = []

    def complete(self, system, user):
        assert system == self.prompt
        self.sent.append(json.loads(user))
        return ModelReply(json.dumps(next(self.answers), ensure_ascii=False), usage={"total_tokens": 4})


def profile(*names):
    u = UserInput(text="、".join(names), status="applied")
    return Profile(inputs=[u], businesses=[
        Business(name=name, evidence=[Evidence(input_id=u.id, quote=name)]) for name in names])


def add(p, scope, value, label="说明", **kw):
    u = UserInput(text=value, status="applied")
    p.inputs.append(u)
    f = Fact(scope=scope, label=label, value=value, evidence=[Evidence(input_id=u.id, quote=value)], **kw)
    p.facts.append(f)
    return f


def test_clarify_partial_claim_with_real_objects_only_and_no_mutations():
    p = profile("日租", "长租", "车位", "内部专案")
    add(p, None, "部分可月付", issue="适用范围待确认")
    add(p, p.businesses[-1].id, "折扣九折", visibility="private")
    add(p, "brand", "某区某路朝东第三间", label="公司地址", visibility="public")
    add(p, "brand", "12345678910", label="联系方式")
    before = p.model_dump()
    client = Replies({"question": "哪些可以月付？", "choices": ["新产品", "猜测"], "scope": "B1"})
    result = propose(client, p)
    assert result["scope"] is None and result["multiple"]
    assert result["choices"] == [{"text": b.name, "scope": b.id} for b in p.businesses[:3]]
    assert result["purpose"] == "适用范围"
    sent = json.dumps(client.sent, ensure_ascii=False)
    for hidden in ["内部专案", "折扣九折", "某路", "12345678910", "evidence", p.id]:
        assert hidden not in sent
    assert p.model_dump() == before


def test_skip_low_value_interview_and_resume_only_on_request():
    p = profile("定做制服")
    add(p, p.businesses[0].id, "交付前免费试穿", kind="rule")
    assert propose(Replies(), p)["question"] == ""
    assert propose(Replies(), profile("新项目"), skipped=["做哪些？", "顾客怎么选？"])["question"] == ""
    client = Replies({"question": "制服可以改哪些地方？", "scope": "B1",
                      "choices": ["袖子", "领口", "100%成功", "费用200元", "其他"]})
    result = propose(client, p, focus=p.businesses[0].id)
    assert result["scope"] == p.businesses[0].id
    assert [x["text"] for x in result["choices"]] == ["袖子", "领口"]


def test_previous_question_and_untrusted_response_cannot_force_an_action():
    p = profile("上门装配")
    client = Replies({"question": "请问上门如何预约？"},
                     {"question": "胜率多少？", "facts": [{"visibility": "public"}]})
    result = propose(client, p, skipped=["上门如何预约?"], focus=p.businesses[0].id)
    assert result["usage"] == {"total_tokens": 8}
    assert not result["question"] and not result["choices"] and not p.entries
    assert "repair" in client.sent[1] and "previous_output" not in client.sent[1]


def test_staff_assignments_are_not_invented_and_known_answers_end_the_turn():
    p = profile("业务甲", "业务乙")
    add(p, "brand", "小陈和小杨各管一块")
    client = Replies({"question": "这两项分别谁负责？", "scope": "B1",
                      "choices": ["小陈负责业务甲", "小杨负责业务乙"]})
    guide = propose(client, p)
    assert client.sent[0]["task"] == "人员分工"
    assert guide["question"] and guide["choices"] == [] and guide["scope"] is None
    add(p, p.businesses[1].id, "小陈负责业务乙")
    p.inputs[-1].question = guide["question"]
    assert not propose(Replies(), p)["question"]


def test_web_opening_uses_only_industry_and_remembers_skips(tmp_path):
    import pytest
    from brand_intake.workspace import Workspace

    client = Replies({"question": "平时主要提供哪些服务？", "choices": ["调律", "换弦", "免费", "当天交付"]})
    client.prompt = OPENING
    app = Workspace(tmp_path, client)
    s = app.action("create", {})

    def act(route, **data):
        return app.action(route, {"id": s["profile"]["id"], "version": s["version"], **data})

    s = act("basic", name="练习室", industry="自定义 / 钢琴维护", contact="前台内线")
    with pytest.raises(ValueError, match="公司地址"):
        act("interview")
    assert not client.sent
    s = act("basic", address="虚构路", address_public=True, contact_public=True)
    g = act("interview")["guide"]
    assert client.sent == [{"industry": "钢琴维护"}]
    assert [c["text"] for c in g["choices"]] == ["调律", "换弦"]
    assert g["basis"]["direction"] == "具体业务" and g["multiple"]
    assert not act("open")["profile"]["businesses"]
    s = act("skip", question=g["question"])
    assert g["question"] in act("open")["profile"]["dismissed"]
    assert not act("interview")["guide"]["question"] and len(client.sent) == 1


def test_product_pair_has_one_subject_and_service_details_end_follow_up():
    p = profile("上衣", "围巾")
    client = Replies({"question": "上衣和围巾有什么不同？"},
                     {"question": "围巾有哪些材质？", "choices": ["纯棉", "羊毛"]})
    client.prompt = DETAIL
    result = propose(client, p)
    assert len(client.sent) == 2 and result["scope"] == p.businesses[1].id
    assert [c["text"] for c in result["choices"]] == ["纯棉", "羊毛"]
    add(p, p.businesses[1].id, "纯棉", label="经营项目")
    assert not propose(Replies(), p)["question"]


def test_clarifying_long_scope_keeps_every_merchant_item():
    p = profile(*(f"型号{c}" for c in "甲乙丙丁戊己庚辛"))
    add(p, None, "部分可以刻字", issue="适用范围待确认")
    client = Replies({"question": "哪些型号可以刻字？", "choices": ["猜测"]})
    result = propose(client, p)
    assert [c["text"] for c in result["choices"]] == [b.name for b in p.businesses]
