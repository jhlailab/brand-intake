import json
from brand_intake import cards, nine
from brand_intake.workspace import Workspace
from brand_intake.model_client import ModelReply, ModelError

class Model:
    model = "offline"
    def __init__(self):
        self.sent = []
        self.fail = False
    def complete(self, system, user):
        if system.startswith("你是品牌访谈员的选项编辑"):
            return ModelReply(json.dumps({"choices":json.loads(user)["existing"]}))
        r = json.loads(user)
        self.sent.append(r)
        if self.fail:
            raise ModelError("模拟失败")
        if r.get("latest"):
            reply = {"question":{"field":"brand_features","text":"经营特点有哪些？","choices":["手工制作","接受定制"]}}
        elif r.get("first"):
            reply = {"question":{"field":"main_products","text":"主要卖什么？","choices":["甲","乙"]}}
        else:
            reply = {"candidates":[{"field":"main_products","text":"甲","basis":"S1"},
                {"field":"feature_details","text":"甲手工制作","basis":"S1","applies_to":"甲"}],"question":None}
        return ModelReply(json.dumps(reply,ensure_ascii=False))

def test_new_session_confirm_share_export_and_revoke(tmp_path):
    w=Workspace(tmp_path,Model())
    p=w.action("create",{})
    def call(route,**kw):
        nonlocal p
        result=w.action(route,{"id":p["profile"]["id"],"version":p["version"],"card_version":p.get("card",{}).get("version"),**kw})
        if "profile" in result:p=result
        return result
    call("basic",name="店",industry="店铺",address="虚构地址")
    call("card",start=True)
    assert p["card"]["open_turn"]["field"]=="main_products"
    call("answer",text="甲手工制作，电话13800000000，地址虚构地址")
    assert "13800000000" not in str(w.client.sent)
    assert "虚构地址" not in str(w.client.sent)
    assert p["card"]["open_turn"]["field"] == "brand_features"
    vid=p["card"]["state"]["values"][0]["id"]
    assert call("export")["fields"]["main_products"]==""
    assert p["card"]["result"]["pending_count"] == 0
    assert call("export")["fields"]["main_products"]==""
    call("share",field="main_products",allowed=True)
    assert call("export")["fields"]["main_products"]=="甲手工制作，电话13800000000，地址虚构地址"
    assert call("export",purpose="internal")["card"]["values"][0]["text"]=="甲手工制作，电话13800000000，地址虚构地址"
    call("value",vid=vid,do="edit",text="乙")
    assert call("export")["fields"]["main_products"]==""
    call("open")
    assert p["card"]["result"]["fields"][3]["text"]=="乙"

def test_scope_and_compatibility():
    s=cards.create({"name":"店","industry":"家具","address":"虚构路"})
    cards.add(s,"main_products","床")
    cards.add(s,"feature_details","仅成品","床")
    cards.add(s,"brand_features","支持定制","餐桌")
    assert "床：仅成品" in nine.compat(s,shared_only=False)["fields"]["feature_details"]
    s2=cards.create({"name":"店","industry":"家具","address":"虚构路"})
    cards.add(s2,"main_products","床")
    cards.add(s2,"brand_features","现货")
    assert not nine.compat(s2,shared_only=False)["compatible_with_geo_form"]
    cards.share(s2,"company_address",True)
    cards.save_base(s2,{"address":"另一个地址"})
    assert nine.compat(s2)["fields"]["company_address"]==""

def test_repair_keeps_previous_usable_candidates():
    from brand_intake.model_client import ModelReply
    class Script:
        model="offline"
        def __init__(self):
            self.replies=iter([
                {"question":{"field":"main_products","text":"主要卖什么？","choices":["甲","乙"]}},
                {"candidates":[{"field":"main_products","text":"甲","basis":"S1"}],"question":{"field":"main_products","text":"主要卖什么？","choices":["甲","乙"]}},
                {"candidates":[{"field":"feature_details","text":"甲手工制作","basis":"S1"}],"question":None}
            ])
        def complete(self,system,user):
            if system.startswith("你是品牌访谈员的选项编辑"):
                return ModelReply(json.dumps({"choices":json.loads(user)["existing"]}))
            if json.loads(user).get("question_only"):
                return ModelReply(json.dumps({"question":{"field":"brand_features","text":"有什么特点？","choices":["手工","定制"]}}))
            return ModelReply(json.dumps(next(self.replies),ensure_ascii=False))
    m=Script()
    state=cards.advance(cards.create({"name":"店","industry":"行业","address":"测试路"}),m)
    state=cards.answer(state,m,text="甲手工制作")
    assert {v.field for v in state.values}=={"main_products","feature_details"}
    assert state.open_turn.field == "brand_features"
