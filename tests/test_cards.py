"""Confirmation-first nine-field flow with offline replies. No model is called."""
import json

import pytest

from brand_intake import cards, nine
from brand_intake.cards import CardStore, advance, answer, ask, confirm, create, edit, reject, remove, retry, share
from brand_intake.model_client import ModelError, ModelReply


class Replies:
    model = "offline"

    def __init__(self, *answers):
        self.answers = iter(answers)
        self.sent = []

    def complete(self, system, user):
        assert system == cards.PROMPT
        self.sent.append(json.loads(user))
        if self.sent[-1].get("question_only"):
            field = self.sent[-1]["remaining"][0]
            item = {"candidates": [], "question": question(field, {"brand_features":"经营上有什么特点？","feature_details":"具体怎么做的？",
                "target_customers":"哪些人经常来？","average_order_value":"一单通常花多少钱？",
                "brand_positioning":"希望给顾客什么印象？"}.get(field, "主要卖什么？"), ["甲", "乙"])}
        else:
            item = next(self.answers)
        if isinstance(item, Exception):
            raise item
        return ModelReply(json.dumps(item, ensure_ascii=False), usage={"total_tokens": 3})


def candidate(field, text, basis, **extra):
    return {"field": field, "text": text, "basis": basis, "applies_to": None, "replaces": None, **extra}


def question(field, text, choices=(), multiple=True):
    return {"field": field, "text": text, "choices": list(choices), "multiple": multiple, "why": "检查用"}


def started(client):
    state = create({"name": "测试店", "industry": "测试行业", "address": "某市某区某路 1 号"})
    return advance(state, client)


def test_only_confirmed_and_shared_values_enter_the_export(tmp_path):
    client = Replies(
        {"candidates": [], "question": question("main_products", "平时主要卖什么？", ["甲", "乙"])},
        {"candidates": [candidate("main_products", "甲", "S1"), candidate("brand_features", "全国第一", "S1")],
         "question": None},
        {"candidates": [], "question": None},
    )
    state = started(client)
    assert state.open_turn.choices == ["甲", "乙"]
    assert client.sent[0]["industry"] == "测试行业" and "某路" not in json.dumps(client.sent, ensure_ascii=False)
    state = answer(state, client, selected=["甲"])
    pending = [v for v in state.values if v.status == "pending"]
    assert [v.text for v in pending] == ["甲"]
    # A null question still leaves the remaining fields to cover.
    assert not state.finished and state.open_turn.field == "brand_features"
    assert not state.error
    # Nothing is confirmed, so nothing is exported and required fields are still missing.
    assert nine.compat(state, shared_only=False)["fields"]["main_products"] == ""
    assert "主营产品" in nine.compat(state, shared_only=False)["missing_required"]
    confirm(state, pending[0].id)
    assert nine.compat(state, shared_only=False)["fields"]["main_products"] == "甲"
    # Confirmation is not permission: shared_only export stays empty until allowed.
    shared = nine.compat(state)
    assert shared["fields"]["main_products"] == "" and "main_products" in shared["withheld_fields"]
    share(state, "main_products", True)
    assert nine.compat(state)["fields"]["main_products"] == "甲"
    assert "品牌特点" in nine.compat(state)["missing_required"]


def test_candidates_without_merchant_words_are_dropped_not_confirmed():
    client = Replies(
        {"candidates": [], "question": question("main_products", "主要卖什么？", ["甲", "乙", "丙"])},
        {"candidates": [candidate("main_products", "甲", "S1"), candidate("main_products", "丙", "丙"),
                        candidate("feature_details", "甲每月售出 300 件", "S1"),
                        candidate("brand_features", "甲很好", ""), candidate("main_products", "甲", "S1")],
         "question": None},
        {"candidates": [], "question": None},
    )
    state = answer(started(client), client, selected=["甲"])
    texts = [v.text for v in state.values if v.status == "pending"]
    assert texts == ["甲"]
    turn = state.turns[0]
    assert len(turn.notes) == 4 and "不是商家原话" in turn.notes[0]
    assert turn.calls == 1


def test_edits_replace_old_values_and_rejected_never_return():
    client = Replies(
        {"candidates": [], "question": question("main_products", "主要卖什么？", ["甲", "乙"])},
        {"candidates": [candidate("main_products", "甲", "S1"), candidate("main_products", "乙", "S2")],
         "question": question("feature_details", "甲和乙有什么不同？", ["材料", "做法", "交期"])},
    )
    state = answer(started(client), client, selected=["甲", "乙"])
    first = state.values[0].id
    confirm(state, first)
    edit(state, first, "甲和乙")
    assert [v.status for v in state.values][:1] == ["confirmed"] and state.values[0].edited
    other = candidate("main_products", "只卖乙", "S1", replaces=first)
    client.answers = iter([{"candidates": [other], "question": None}, {"candidates": [], "question": None}])
    state = answer(state, client, text="现在只卖乙了")
    newer = next(v for v in state.values if v.status == "pending" and v.replaces)
    confirm(state, newer.id)
    view = nine.compat(state, shared_only=False)["fields"]
    assert view["main_products"] == "只卖乙" and [v.status for v in state.values] == ["superseded", "pending", "confirmed"]
    remove(state, newer.id)
    remove(state, state.values[1].id)
    assert nine.compat(state, shared_only=False)["fields"]["main_products"] == ""
    assert all(v.status != "confirmed" for v in state.values)


def test_model_cannot_confirm_choose_status_or_ask_skipped_fields():
    client = Replies(
        {"candidates": [], "question": question("main_products", "主要卖什么？", ["甲", "乙"])},
        {"candidates": [candidate("main_products", "甲", "S1")],
         "question": question("average_order_value", "大概什么价位？", ["面议", "50 元以内"])},
    )
    state = started(client)
    # The merchant has skipped every field before the price, so the price card is next.
    state.skipped = ["feature_details", "brand_features", "target_customers"]
    state = answer(state, client, selected=["甲"])
    assert state.open_turn.field == "average_order_value"
    # Asking the skipped field again or claiming a status triggers one repair each; a
    # second invalid reply ends the turn without touching any value.
    client.answers = iter([
        {"candidates": [{"field": "main_products", "text": "甲", "basis": "S1", "status": "confirmed"}],
         "question": question("average_order_value", "换个说法问价位？", ["面议", "50 元以内"])},
        {"candidates": [], "question": question("average_order_value", "客单价大概多少？", ["面议", "50 元以内"])},
    ])
    state = answer(state, client, skip=True)
    assert state.skipped[-1] == "average_order_value" and client.sent[-2]["skipped"][-1] == "average_order_value"
    assert not state.error, state.error
    assert state.open_turn.field == "brand_positioning"
    assert state.turns[-2].repairs == ["只输出 candidates 和 question 两个键，按约定格式填写，不要输出其他内容",
                                       "字段 average_order_value 商家已经跳过，不要再问，换一个方向或结束"]
    assert state.open_turn.choices
    assert [v.text for v in state.values] == ["甲"] and state.values[0].status == "pending"


def test_sensitive_or_inducing_questions_are_repaired_or_cleaned():
    client = Replies(
        {"candidates": [], "question": question("main_products", "您的联系电话是多少？", ["13800000000"])},
        {"candidates": [], "question": question("main_products", "主要卖什么？", ["甲", "其他", "行业领先", "乙"])},
    )
    state = started(client)
    assert state.open_turn.choices == ["甲", "乙"]
    assert state.turns[0].calls == 2 and len(state.turns[0].repairs) == 1
    assert "联系方式" in state.turns[0].repairs[0]
    client.answers = iter([{"candidates": [candidate("main_products", "甲", "S1")],
                            "question": question("feature_details", "你们的核心竞争力是什么？", ["高端"])},
                           {"candidates": [], "question": question("feature_details", "做法上有什么不同？", ["手工", "机加工"])},
                           {"candidates": [], "question": question("feature_details", "平时怎么做的？", ["手工", "机加工"])}])
    state = answer(state, client, selected=["甲"])
    assert state.turns[-2].repairs == ["问题要用商家熟悉的日常说法，不用营销术语"]
    assert state.open_turn.question == "做法上有什么不同？"


def test_model_failure_keeps_confirmed_values_and_allows_manual_entry():
    client = Replies({"candidates": [], "question": question("main_products", "主要卖什么？", ["甲", "乙"])})
    state = started(client)
    client.answers = iter([{"candidates": [candidate("main_products", "甲", "S1")], "question": None},
                           {"candidates": [], "question": None}])
    state = answer(state, client, selected=["甲"])
    confirm(state, state.values[0].id)
    cards.finish(state)
    before = nine.compat(state, shared_only=False)["fields"]
    client.answers = iter([ModelError("模型请求超时。")])
    state = ask(state, client, "average_order_value")
    assert state.error == "模型请求超时。" and state.open_turn is None
    assert nine.compat(state, shared_only=False)["fields"] == before
    cards.add(state, "average_order_value", "面议")
    assert nine.compat(state, shared_only=False)["fields"]["average_order_value"] == "面议"
    # Garbage twice in a row: the answer stays, the error is recorded, nothing is confirmed.
    client.answers = iter(["not json", {"question": "x"}])
    state = ask(state, client, "target_customers")
    assert "模型没有给出可用的结果" in state.error and state.open_turn is None
    assert not any(v.field == "target_customers" for v in state.values)


def test_hints_are_processed_as_merchant_words_without_contact_details():
    client = Replies({"candidates": [candidate("main_products", "甲和乙", "S1"),
                                     candidate("brand_features", "电话 13800000000", "S1")],
                      "question": None},
                     {"candidates": [], "question": None})
    state = create({"name": "测试店", "industry": "测试行业", "address": "某路 1 号",
                    "hints": "我们卖甲和乙。\n电话 13800000000"})
    state = advance(state, client)
    assert state.open_turn.field == "main_products"
    assert [v.text for v in state.values if v.status == "pending"] == ["甲和乙"]
    assert "13800000000" not in json.dumps(client.sent, ensure_ascii=False)


def test_user_text_and_choices_are_both_merchant_words_for_basis():
    client = Replies(
        {"candidates": [], "question": question("main_products", "主要卖什么？", ["甲", "乙"], multiple=False)},
        {"candidates": [candidate("main_products", "乙", "S2"),
                        candidate("feature_details", "只有乙可以加急", "S1"),
                        candidate("feature_details", "甲可以加急", "S1"),
                        candidate("feature_details", "甲可以加急", "S3")],
         "question": None},
        {"candidates": [], "question": None},
    )
    state = answer(started(client), client, selected=["乙"], text="乙可以加急，甲不行")
    # S1 is the typed answer, S2 the selected choice. Reject a reversal of the explicit negation.
    assert [v.text for v in state.values if v.status == "pending"] == ["乙", "只有乙可以加急"]
    assert any("不是商家原话" in n for n in state.turns[0].notes)


def test_cannot_finish_without_any_product():
    client = Replies({"candidates": [], "question": None},
                     {"candidates": [], "question": question("main_products", "主要卖什么？", ["甲", "乙"])})
    state = started(client)
    assert state.open_turn.question == "主要卖什么？"
    assert state.turns[0].repairs == ["商家还没有任何主营产品，不能结束，请先问主营产品"]


def test_turn_limit_finishes_the_flow():
    client = Replies()
    wording = ["平时卖什么？", "店里有哪些货？", "主要经营什么？", "卖些什么东西？", "有哪些商品？", "店里卖啥？",
               "主营的东西是什么？", "都卖些什么？", "有什么可买的？", "经营哪些货品？", "货架上有什么？",
               "主要出货是什么？", "店里主打什么货？", "平时卖啥货？", "常见的东西有哪些？"]
    client.answers = iter([{"candidates": [], "question": question("main_products", wording[i], ["甲", "乙"])}
                           for i in range(cards.MAX_TURNS + 3)])
    state = started(client)
    while state.open_turn is not None and not state.finished:
        state = answer(state, client, text=f"第 {len(state.turns)} 次回答")
    assert not state.error, state.error
    assert len(state.turns) <= cards.MAX_TURNS and state.finished
    assert {t.field for t in state.turns} == set(cards.MODEL_FIELDS)
    assert all(t.choices for t in state.turns)


def test_store_round_trip_and_invalid_ids(tmp_path):
    store = CardStore(tmp_path)
    state = store.save(create({"name": "店", "industry": "行业", "address": "路"}))
    assert store.list() == [state.id]
    assert store.read(state.id).base.name == "店"
    with pytest.raises(ValueError):
        store.read("../../etc/passwd")
    with pytest.raises(ValueError):
        cards.create({"name": "店", "industry": "行业", "address": "路", "industry_source": "guessed"})


def test_compat_reports_missing_and_overlong_values():
    state = create({"name": "店", "industry": "行业", "address": "路"})
    report = nine.compat(state, shared_only=False)
    assert report["missing_required"] == ["主营产品", "品牌特点"] and not report["compatible_with_geo_form"]
    assert report["facts_key_map"]["main_products"] == "products"
    with pytest.raises(ValueError):
        cards.add(state, "average_order_value", "x" * 101)
    with pytest.raises(ValueError):
        answer(state, Replies(), selected=["不存在"])


def test_model_can_choose_order_and_skip_without_losing_unasked_fields():
    first = question("target_customers", "平时谁来得多？", ["学生", "上班族"])
    client = Replies({"question": first}, *[{"question": None} for _ in cards.MODEL_FIELDS])
    state = started(client)
    assert state.open_turn.field == "target_customers"
    cards.skip(state, client)
    assert state.skipped == ["target_customers"]
    while state.open_turn:
        assert len(state.open_turn.choices) >= 2
        answer(state, client, text="自己填写")
    assert state.finished and not state.error
    assert len(state.turns) == len(cards.MODEL_FIELDS)
    assert set(t.field for t in state.turns) == set(cards.MODEL_FIELDS)
    assert not cards.remaining_fields(state)


def test_no_options_requests_model_repair():
    client = Replies({"question": question("main_products", "卖什么？")},
                     {"question": question("main_products", "有什么早餐？", ["豆浆", "包子"])})
    state = started(client)
    assert state.open_turn.choices == ["豆浆", "包子"]
    assert client.sent[-1]["repair"]


def test_missing_question_does_not_mark_session_complete():
    class NoNext:
        model = "offline"

        def complete(self, system, user):
            return ModelReply('{"candidates":[],"question":null}')

    state = started(Replies({"question": question("main_products", "平时卖什么？", ["甲", "乙"])}))
    answer(state, NoNext(), text="甲")
    assert not state.finished and state.error
    assert state.turns[-1].text == "甲"
    retry(state, Replies({"question": question("target_customers", "顾客主要是谁？", ["居民", "游客"])}))
    assert state.open_turn.field == "target_customers"
    assert not state.error
