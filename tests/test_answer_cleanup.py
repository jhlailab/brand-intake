import json
from threading import Event

from brand_intake import answer_cleanup as cleanup, cards, interview_flow
from brand_intake.model_client import ModelReply


def test_price_preserves_range_and_rejects_new_amounts():
    class Client:
        def complete(self, system, user):
            return ModelReply(json.dumps({"text":"399元起"}))

    assert cleanup.polish(Client(), cleanup.PRICE, "200到一万之间吧，反正什么都有") == "200–10000元"
    assert cleanup.polish(Client(), cleanup.PRICE, "800元起") == "800元起"


def test_background_cleanup_respects_manual_edit():
    release = Event()
    started = Event()

    class Client:
        def complete(self, system, user):
            started.set()
            release.wait(3)
            return ModelReply('{"text":"沙发、窗帘"}')

    state = cards.create({"industry":"家具"})
    state.turns.append(cards.Turn(n=1,field="main_products",question="主要卖什么？",text="主要卖沙发、窗帘"))
    interview_flow.save_answers(state)
    cleaner = cleanup.Cleanup()
    try:
        client = Client()
        cleaner.collect(state, client)
        assert started.wait(2)
        row = state.values[0]
        assert row.cleaning and not release.is_set()
        cards.edit(state, row.id, "手动修改")
        release.set()
        cleaner.pool.shutdown()
        cleaner.collect(state, client)
        assert row.text == "手动修改" and not row.cleaning
    finally:
        release.set()
        cleaner.pool.shutdown()


def test_multiselect_does_not_trigger_cleanup_for_suggested_options():
    state = cards.create({"industry":"家具"})
    choices = [f"产品{i}" for i in range(cards.MAX_CHOICES)]
    state.turns.append(cards.Turn(n=1, field="main_products", question="主要做什么？", choices=choices))
    cards.record_answer(state,selected=choices,text="还做定制")
    interview_flow.save_answers(state)
    assert len(state.values) == cards.MAX_CHOICES + 1
    assert [v.text for v in state.values if v.cleaning] == ["还做定制"]


def test_unknown_answer_is_not_brand_data_and_keeps_selected_options():
    state = cards.create({"industry":"家具"})
    state.turns.append(cards.Turn(n=1, field="brand_features", question="有哪些特点？", choices=["可定制"]))
    cards.record_answer(state, selected=["可定制"], text="不知道。")
    interview_flow.save_answers(state)
    state.turns.append(cards.Turn(n=2, field="feature_details", question="如何配送？"))
    cards.record_answer(state, text="我还不清楚呢。")
    interview_flow.save_answers(state)
    class Client:
        def complete(self, system, user):
            return ModelReply('{"status":"empty","text":""}')

    cleaner = cleanup.Cleanup()
    cleaner.collect(state, Client())
    cleaner.pool.shutdown()
    cleaner.collect(state, Client())
    assert [v.text for v in state.values if v.status == "confirmed"] == ["可定制"]
    assert not state.skipped
    assert not cleanup.is_nonanswer("不知道具体时间，但可以上门安装")

def test_model_understands_partial_answers_and_indirect_nonanswers():
    class Client:
        def complete(self, system, user):
            payload = json.loads(user)
            assert payload["question"] == "平时谁来买？"
            if "写字楼" in payload["answer"]:
                return ModelReply('{"status":"valid","text":"周边上班族（午餐时段）"}')
            return ModelReply('{"status":"empty","text":""}')

    context = {"question":"平时谁来买？","industry":"早餐店","selected":["学生"]}
    assert cleanup.polish(Client(), "target_customers", "这问题得回去翻翻记录才好说", context) == ""
    assert cleanup.polish(Client(), "target_customers", "不好说，附近写字楼的人中午会来", context) == "周边上班族（午餐时段）"


def test_noise_is_decided_by_model_without_adding_facts_from_selections():
    class Judge:
        def complete(self, system, user):
            data = json.loads(user)
            assert data["selected"] == ["设计独特"]
            return ModelReply('{"status":"empty","text":""}')

    context = {"industry":"家具店","question":"您有哪些品牌特色？","selected":["设计独特"]}
    assert cleanup.review_answer(Judge(),"brand_features","嗯嗯哎呀呀呀呀",context) == ""


def test_previous_session_rechecks_only_custom_input(tmp_path):
    from brand_intake.workspace import Workspace

    state = cards.create({"industry":"家具零售"})
    cards.add(state, "main_products", "床垫")
    cards.add(state, "main_products", "随意输入没有内容")
    for value in state.values:
        value.basis = value.text
    state.turns.append(cards.Turn(n=1, field="main_products", selected=["床垫"],
                                  text=state.values[-1].text, candidates=[v.id for v in state.values],
                                  recorded=True, processed=True))
    cards.CardStore(tmp_path).save(state)
    saved = Workspace(tmp_path).card(state.id)
    assert [v.cleaning for v in saved.values] == [False, True]
