import json

import pytest

from brand_intake.engine import CLARIFY_PROMPT, Engine, ROW_PROMPT
from brand_intake.model_client import ModelReply
from brand_intake.rows import Observations


class Rows:
    response_protocol = "rows"

    def __init__(self, *responses):
        self.data = iter(responses)

    def complete(self, system, user):
        if "question" in json.loads(user):
            assert system == CLARIFY_PROMPT
        else:
            assert system == ROW_PROMPT
        return ModelReply(json.dumps(next(self.data), ensure_ascii=False))


def row(scope, source, value, **kwargs):
    return {"scope": scope, "source": source, "label": "安排", "value": value, **kwargs}


def test_compact_model_path_keeps_business_revisions_and_withdrawal(tmp_path):
    e = Engine(tmp_path, Rows(
        {"rows": [row("+晨练", "S1", "周四"), row("+夜课", "S2", "周六")], "control": "stop"},
        {"rows": [row("B1", "S1", "周二", replaces="F1")]},
        {"rows": [], "withhold": ["F2"]}))
    p = e.ingest(e.create_session().id, "晨练在周四。夜课在周六。")
    assert not p.stopped
    assert [f.scope for f in p.facts] == [b.id for b in p.businesses]
    p = e.review(p.id, [{"action": "confirm", "id": "all"}] +
                 [{"action": "public", "id": f.id} for f in p.facts])
    revised = e.ingest(p.id, "晨练换到周二")
    assert revised.facts[0].status == "disputed"
    new = revised.facts[-1]
    assert new.replaces == p.facts[0].id and new.visibility == "unknown"
    assert [f["value"] for f in e.export_profile(p.id, "*")["facts"]] == ["周六"]
    p = e.ingest(p.id, "夜课的资料不要披露。")
    assert not e.export_profile(p.id, "*")["facts"]
    assert p.facts[1].visibility == "private"


def test_user_chooses_to_finish_after_adding_something(tmp_path):
    e = Engine(tmp_path, Rows({"rows": [row("brand", "S1", "周三")], "tips": ["一般几点？"]}))
    p = e.ingest(e.create_session().id, "固定周三开放。先不填了。")
    assert p.stopped and not p.suggestions and p.facts[0].status == "pending"


@pytest.mark.parametrize("bad", [row("B9", "S1", "可预约"), row("F2", "S1", "可预约"),
                                 row("brand", "S5", "可预约"), row("+测试", "S1", "可预约", status="confirmed"),
                                 row("brand", "S1", "可预约", visibility="public")])
def test_rows_still_require_authorized_operations_and_valid_references(tmp_path, bad):
    response = {"rows": [row("brand", "S1", "可预约"), bad]}
    e = Engine(tmp_path, Rows(response, response))
    sid = e.create_session().id
    with pytest.raises(ValueError, match="未写入"):
        e.ingest(sid, "可预约")
    assert not e.get_profile(sid).entries


def test_compact_ambiguity_and_customer_question():
    d = Observations.model_validate({
        "rows": [row("?", "S1", "周三", issue="哪项业务？"),
                 row("+练习", "S2", "几点？", kind="customer_question")],
        "ask": "周三是哪项业务？"}).delta()
    assert d.next_action == "clarify"
    assert d.fact_operations[0].scope is None and d.fact_operations[0].issue
    assert d.fact_operations[1].kind == "customer_question"
    assert d.fact_operations[1].scope == d.business_candidates[0].ref


def test_an_attribute_question_must_not_become_a_third_business(tmp_path):
    reply = {"rows": [row("+会场", "S1", "场地"), row("+主持", "S2", "主持"),
                      row("+额外费用", "S3", "80 元")],
             "ask": "S3 额外收的 80 元是指哪一项？"}
    e = Engine(tmp_path, Rows(reply, {"ask": "额外收的 80 元是指哪一项？"}))
    p = e.ingest(e.create_session().id, "提供场地，承接主持，通常再收80 元。")
    assert p.clarifications == ["额外收的 80 元是指哪一项？"]
    assert len(e.call_log) == 2 and e.call_log[-1]["repair"] == "clarification_only"
    assert len(p.businesses) == 2 and p.facts[-1].scope is None and p.facts[-1].issue
    assert e.review(p.id, [{"action": "confirm", "id": "all"}]).facts[-1].status == "pending"


def test_duplicate_qualifier_is_not_transferred_to_neighboring_scope(tmp_path):
    client = Rows({"rows": [
        row("+软装", "S1", "5 周", qualifiers={"起点": "定稿后", "对象": "全套清单"}),
        row("+设计", "S2", "2 周", qualifiers={"起点": "定稿后", "对象": "全套清单"})]},
        {"rows": [row("B2", "S1", "3 周", replaces="F2")], "resolved": ["F2"]})
    e = Engine(tmp_path, client)
    p = e.ingest(e.create_session().id, "软装定稿后5 周交全套清单。设计定稿后2 周。")
    assert p.facts[1].qualifiers == {"起点": "定稿后"}
    assert p.facts[1].individual and p.notices
    p = e.review(p.id, [{"action": "confirm", "id": "all"}, {"action": "confirm", "id": p.facts[1].id}])
    p = e.ingest(p.id, "设计改为3 周。")
    assert p.facts[1].status == "disputed"
    assert p.facts[-1].qualifiers == {"起点": "定稿后"}
    assert p.facts[-1].individual and p.facts[-1].status == "pending"


def test_negative_limitation_survives_word_reordering(tmp_path):
    reply = {"rows": [row("+测绘", "S1", "客户要求 9 米", kind="requirement")]}
    e = Engine(tmp_path, Rows(reply))
    p = e.ingest(e.create_session().id, "9 米是客户要求，没有验证。")
    assert p.facts[0].value == "9 米是客户要求，没有验证"
    assert p.facts[0].kind == "requirement"


def test_unsupported_numbers_remain_invalid_after_grounding(tmp_path):
    reply = {"rows": [row("+绘图", "S1", "目标 9 米", kind="requirement")]}
    e = Engine(tmp_path, Rows(reply, reply))
    with pytest.raises(ValueError, match="数字"):
        e.ingest(e.create_session().id, "8 米是目标，没有核实。")


def test_combined_business_reference_is_retained_only_as_an_issue(tmp_path):
    e = Engine(tmp_path, Rows({"rows": [row("B1+B2", "S1", "无需押金")]}))
    p = e.add_business(e.create_session().id, "桌游")
    p = e.add_business(p.id, "拼图")
    p = e.ingest(p.id, "无需押金")
    assert p.facts[0].issue and p.facts[0].scope is None


def test_rewording_cannot_create_claims(tmp_path):
    first = {"rows": [row("?", "S1", "工作日")], "ask": "S1 是说什么？"}
    forged = {"ask": "指什么？", "rows": [row("brand", "S1", "全年无休")]}
    e = Engine(tmp_path, Rows(first, forged))
    p = e.create_session()
    with pytest.raises(ValueError, match="只允许"):
        e.ingest(p.id, "工作日")
    assert not e.get_profile(p.id).facts and len(e.call_log) == 2


def test_missing_explicit_permission_gets_one_repair(tmp_path):
    initial = {"rows": [row("+维修", "S1", "仅线下")]}
    revised = {"rows": initial["rows"] + [row("+维修", "S2", "可以预约")]}
    e = Engine(tmp_path, Rows(initial, revised))
    p = e.ingest(e.create_session().id, "维修仅线下，可以预约。")
    assert len(e.call_log) == 2 and len(p.facts) == 2
    assert p.facts[1].evidence[0].quote == "可以预约。"
    assert not p.notices


def test_a_persistent_gap_remains_an_internal_notice(tmp_path):
    reply = {"rows": [row("+烘干", "S1", "临时停办")]}
    e = Engine(tmp_path, Rows(reply, reply))
    p = e.ingest(e.create_session().id, "烘干临时停办，可以预约。")
    assert len(e.call_log) == 2 and len(p.facts) == 1
    assert "可以预约" in p.notices[0]
    assert "可以预约" not in json.dumps(e.export_profile(p.id, "*"), ensure_ascii=False)
