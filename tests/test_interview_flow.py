"""End-to-end coverage and recovery for the automatic web interview."""
import json
from threading import Event

from brand_intake import cards, interview_flow as flow, nine
from brand_intake.model_client import ModelReply


class MerchantInterview:
    model = "test"

    def __init__(self):
        self.requests = []

    def complete(self, system, user):
        if system.startswith("你是品牌访谈员的选项编辑"):
            return ModelReply(json.dumps({"choices":json.loads(user)["existing"]}))
        request = json.loads(user)
        self.requests.append(request)
        field = next(iter(request["remaining"]))
        questions = {
            "main_products": "店里有哪些产品？",
            "brand_features": "经营上有什么特别的地方？",
            "feature_details": "具体是如何处理配送的？",
            "target_customers": "平时主要是谁来购买？",
            "average_order_value": "每次购买大概花多少钱？",
            "brand_positioning": "您希望大家如何记住这家店？",
        }
        options = ["沙发", "窗帘", "床具", "餐桌椅"] if field == "main_products" else ["甲", "乙"]
        return ModelReply(json.dumps({"question":{"field": field, "text": questions[field], "choices": options}}))


def test_web_answers_survive_broken_reply_and_finish_without_an_extra_request():
    class EarlyStop(MerchantInterview):
        def complete(self, system, user):
            if system.startswith("你是品牌访谈员的选项编辑"):
                return ModelReply(json.dumps({"choices":json.loads(user)["existing"]}))
            if len(self.requests) == 1 and not json.loads(user).get("repair"):
                return ModelReply('{"question":null,"candidates":"bad"}')
            return super().complete(system, user)

    model = EarlyStop()
    state = flow.next_question(cards.create({"industry":"家具店"}), model)
    cards.record_answer(state, selected=state.open_turn.choices, text="定制柜")
    flow.next_question(state, model)
    assert state.open_turn and not state.error
    assert nine.result(state)["fields"][3]["text"] == "沙发、窗帘、床具、餐桌椅、定制柜"
    assert all(v.status == "confirmed" for v in state.values)
    while state.open_turn:
        assert state.open_turn.choices and state.open_turn.field != "main_products"
        cards.record_answer(state, text="自定义回答")
        calls = len(model.requests)
        flow.next_question(state, model)
    assert len(model.requests) == calls
    assert state.finished and len(state.turns) == 6 and not cards.remaining_fields(state)
    assert nine.result(state)["pending_count"] == 0
    assert len(state.values) == 10


def test_prepared_question_runs_before_submit_and_is_reused():
    ready = Event()

    class Client(MerchantInterview):
        def complete(self, system, user):
            if system.startswith("你是品牌访谈员的选项编辑"):
                return ModelReply(json.dumps({"choices":json.loads(user)["existing"]}))
            result = super().complete(system, user)
            if list(json.loads(user)["remaining"]) == ["average_order_value"]:
                ready.set()
            return result

    preview = flow.PricePreview()
    model = Client()
    try:
        state = flow.next_question(cards.create({"industry":"家具店"}), model, preview)
        cards.record_answer(state, selected=["沙发"])
        flow.next_question(state, model, preview)
        assert ready.wait(3)
        assert state.open_turn.field == "brand_features"
        cards.record_answer(state, selected=["甲"])
        flow.next_question(state, model, preview)
        assert state.open_turn.field == "average_order_value"
        assert not state.open_turn.multiple and len(model.requests) == 3
        assert "沙发" in str(model.requests[-1])
    finally:
        preview.pool.shutdown()


def test_review_deduplicates_options():
    class Extra:
        def complete(self, system, user):
            payload = json.loads(user)
            assert payload["industry"] == "家具店"
            assert payload["existing"] == ["沙发","桌子"]
            return ModelReply(json.dumps({"choices":["沙发","桌子","窗帘","窗帘","床头柜","单椅"]}))

    state = cards.create({"industry":"家具店"})
    turn = cards.Turn(n=1, field="main_products", question="主要卖哪些家具？", choices=["沙发","桌子"])
    flow.review_choices(Extra(), state, turn, {"industry":"家具店","confirmed":{}})
    assert turn.choices == ["沙发","桌子","窗帘","床头柜","单椅"]

def test_breakfast_store_can_replace_long_irrelevant_list_with_shorter_answers():
    class Editor:
        def complete(self, system, user):
            task = json.loads(user)
            assert task["shop"] == "街坊早餐店"
            assert task["hints"] == "卖早餐，只做面点"
            assert task["question"] == "早上主要卖什么？"
            assert task["confirmed"]["品牌特点"] == ["现蒸"]
            return ModelReply(json.dumps({"choices":["包子","馒头","花卷"]}))

    state = cards.create({"industry":"餐饮"})
    turn = cards.Turn(n=1, field="main_products", question="早上主要卖什么？",
                      choices=["火锅","烧烤","海鲜大排档","包子","酒馆"])
    flow.review_choices(Editor(), state, turn, {"shop":"街坊早餐店","hints":"卖早餐，只做面点",
                        "industry":"餐饮","confirmed":{"brand_features":[{"text":"现蒸"}]}})
    assert turn.choices == ["包子","馒头","花卷"]


def test_existing_unanswered_question_is_reviewed_once():
    class Editor:
        def complete(self, system, user):
            assert json.loads(user)["shop"] == "早餐铺"
            return ModelReply('{"choices":["油条","豆浆"]}')

    state = cards.create({"name":"早餐铺","industry":"餐饮服务"})
    state.turns.append(cards.Turn(n=1, field="main_products", question="主要卖什么？", choices=["烧烤","火锅"]))
    flow.next_question(state, Editor())
    assert state.open_turn.choices == ["油条","豆浆"]
    assert state.open_turn.context_checked
    assert len(state.turns) == 1


def test_when_only_one_option_survives_rebuild_without_off_topic_list():
    class Editor:
        def complete(self, system, user):
            task = json.loads(user)
            if "existing" in task:
                return ModelReply('{"choices":["蒸饺"]}')
            assert "烧烤" not in user
            assert list(task["remaining"]) == ["main_products"]
            assert task["shop"] == "早餐铺"
            return ModelReply('{"question":{"field":"main_products","text":"早餐通常卖什么？","choices":["蒸饺","小米粥","豆浆"]}}')

    state = cards.create({"name":"早餐铺","industry":"餐饮服务"})
    state.turns.append(cards.Turn(n=1, field="main_products", question="主要卖什么？", choices=["烧烤","火锅","蒸饺"]))
    flow.next_question(state, Editor())
    assert state.open_turn.choices == ["蒸饺","小米粥","豆浆"]


def test_remaining_fields_survive_three_invalid_questions():
    class Invalid:
        def complete(self, system, user):
            return ModelReply('{"question":null}')

    state = cards.create({"industry":"早餐店"})
    for n, key in enumerate(("main_products","brand_features","average_order_value"),1):
        state.turns.append(cards.Turn(n=n,field=key,question="已有问题",text="已回答",recorded=True,processed=True))
    for expected in ("feature_details","target_customers","brand_positioning"):
        flow.next_question(state, Invalid())
        assert state.open_turn.field == expected and not state.finished
        cards.record_answer(state,skip=True)
    flow.next_question(state, Invalid())
    assert state.finished and not state.open_turn
