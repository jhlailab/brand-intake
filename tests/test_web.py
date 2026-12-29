"""Local browser API contracts. No user data, model or persistent server required."""
import json
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest

from brand_intake.engine import Engine, _expand, _view, source_spans
from brand_intake.schemas import Profile

from brand_intake.web import handler
from brand_intake.workspace import Stale, Workspace


def test_browser_origin_and_second_tab_conflict(tmp_path):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler(Workspace(tmp_path))) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        origin = f"http://127.0.0.1:{server.server_port}"

        def post(route, data, status=200, **headers):
            defaults = {"Origin": origin, "Content-Type": "application/json", "X-Brand-Intake": "1"}
            conn = HTTPConnection(*server.server_address, timeout=5)
            try:
                conn.request("POST", "/api/" + route, json.dumps(data), defaults | headers)
                response = conn.getresponse()
                body = json.loads(response.read())
                assert response.status == status, body
                return body
            finally:
                conn.close()

        try:
            post("create", {}, 403, Origin="https://other.invalid")
            post("create", {}, 403, Host="other.invalid")
            post("create", {}, 403, **{"X-Brand-Intake": ""})
            assert post("sessions", {})["sessions"] == []
            first = post("create", {})
            sid = first["profile"]["id"]
            state = {"id": sid, "version": first["version"]}
            saved = post("basic", dict(state, name="小满"))
            post("basic", dict(state, name="旧窗口"), 409)
            assert post("open", {"id": sid}) == saved
        finally:
            server.shutdown()
            thread.join()


def test_basic_fields_default_private_and_revoke_on_edit(tmp_path):
    ws = Workspace(tmp_path)
    current = ws.action("create", {})
    state = {"id": current["profile"]["id"], "version": current["version"]}
    saved = ws.action("basic", dict(state, name="西岭", area="松山区", contact="仅内部联络"))
    state["version"] = saved["version"]
    assert all(saved["basic"].values())
    public = ws.action("export", state)
    assert public["brand"]["name"] is None and not public["facts"]
    shared = ws.action("basic", dict(state, name_public=True, area="松山区", area_public=True))
    state["version"] = shared["version"]
    public = ws.action("export", state)
    assert public["brand"]["name"] == "西岭"
    assert [f["value"] for f in public["facts"]] == ["松山区"]
    shared = ws.action("basic", dict(state, contact="仅内部联络", contact_public=True))
    state["version"] = shared["version"]
    assert "仅内部联络" not in str(_view(Profile.model_validate(shared["profile"])))
    updated = ws.action("basic", dict(state, name="新称呼", area="西城区", contact=""))
    assert updated["basic"]["contact"] is None
    assert updated["basic"]["area"] != saved["basic"]["area"]
    state["version"] = updated["version"]
    public = ws.action("export", state)
    assert public["brand"]["name"] is None and not public["facts"]


def test_move_correct_authorize_then_delete_preserves_only_internal_evidence(tmp_path):
    ws = Workspace(tmp_path)
    current = ws.action("create", {})
    sid = current["profile"]["id"]

    def action(route, **fields):
        nonlocal current
        response = ws.action(route, dict(fields, id=sid, version=current["version"]))
        if "profile" in response:
            current = response
        return response

    a, b = [action("business", name=n)["profile"]["businesses"][-1]["id"] for n in ["整租", "分租"]]
    old = action("fact", scope=a, label="起租", value="三个月", confirm=True, public=True)
    key = old["profile"]["facts"][-1]["id"]
    assert not action("export", scope=b)["facts"]
    edited = action("fact", fact_id=key, scope=b, label="起租", value="两个月", confirm=True)
    assert not action("export", scope="*")["facts"]
    revision = edited["profile"]["facts"][-1]["id"]
    action("review", operations=[{"action": "public", "id": revision}])
    assert not action("export", scope=a)["facts"]
    row, = action("export", scope=b)["facts"]
    assert row["value"] == "两个月" and row["business_name"] == "分租"
    assert len(row["source_ids"]) == 2 and "evidence" not in row
    action("review", operations=[{"action": "delete", "id": revision}])
    assert Workspace(tmp_path).action("open", {"id": sid}) == current
    assert not action("export", scope="*")["facts"]
    history = action("export", purpose="internal")["facts"]
    assert [f["status"] for f in history] == ["superseded", "deleted"]
    assert [e["input_id"] for e in history[-1]["evidence"]] == row["source_ids"]


def test_split_revision_must_have_one_owner_and_contiguous_evidence():
    spans = source_spans("从选定尺寸后算，五天内交货。")
    rows = [dict(scope="B1", source="S1", label="起点", value="选定尺寸后", replaces="F1"),
            dict(scope="B1", source="S2", label="交货", value="五天内交货", replaces="F1")]
    delta = Engine._parse(json.dumps({"rows": rows, "ask": []}), True, spans)
    _expand(delta, {}, spans)
    change, = delta.fact_operations
    assert change.quote == "从选定尺寸后算，五天内交货。"
    assert change.value == change.quote[:-1]
    rows[1]["scope"] = "B2"
    with pytest.raises(ValueError):
        Engine._parse(json.dumps({"rows": rows}), True, spans)
    rows[1]["source"] = "S2+S1"
    invalid = Engine._parse(json.dumps({"rows": rows[1:]}), True, spans)
    with pytest.raises(ValueError):
        _expand(invalid, {}, spans)


def test_delete_removes_only_the_chosen_session_file(tmp_path):
    ws = Workspace(tmp_path)
    keep = ws.action("create", {})["profile"]["id"]
    gone = ws.action("create", {})["profile"]["id"]
    assert ws.action("delete", {"id": gone}) == {"id": gone, "deleted": True}
    assert [r["id"] for r in ws.action("sessions", {})["sessions"]] == [keep]
    assert sorted(p.name for p in (tmp_path / "sessions").iterdir()) == [keep + ".json"]
    with pytest.raises(ValueError):
        ws.action("open", {"id": gone})
    with pytest.raises(ValueError):
        ws.action("delete", {"id": "../../etc/passwd"})
    with pytest.raises(ValueError):
        ws.action("delete", {"id": gone})


def test_web_cards_ask_every_field_and_save_exact_selections(tmp_path):
    from brand_intake import cards, interview_flow
    from brand_intake.model_client import ModelReply

    class Scripted:
        model = "offline"

        def __init__(self):
            self.sent = []

        def complete(self, system, user):
            if system.startswith("你是品牌访谈员的选项编辑"):
                return ModelReply(json.dumps({"choices":json.loads(user)["existing"]}))
            assert system == interview_flow.PROMPT
            request = json.loads(user)
            self.sent.append(request)
            ask = next(k for k in ("main_products","feature_details","brand_features","target_customers",
                                    "average_order_value","brand_positioning") if k in request["remaining"])
            reply = {"question": {"field": ask, "text": f"关于{ask}的情况？", "choices": ["甲", "乙"]}}
            return ModelReply(json.dumps(reply, ensure_ascii=False), usage={"total_tokens": 4})

    client = Scripted()
    ws = Workspace(tmp_path, client)
    current = ws.action("create", {})
    sid = current["profile"]["id"]

    def action(route, **fields):
        nonlocal current
        return ws.action(route, {"id": sid, "version": current["version"],
                                 "card_version": current.get("card", {}).get("version"), **fields})

    with pytest.raises(ValueError, match="基本信息"):
        action("answer", skip=True)
    current = action("basic", name="木语家居", industry="家具店", address="虚构路 1 号")
    current = action("card")
    assert current["card"]["state"]["base"] == {"name": "木语家居", "industry": "家具店",
                                                 "address": "虚构路 1 号", "industry_source": "custom",
                                                 "address_note": "", "hints": ""}
    assert current["card"]["result"]["fields"][3]["status"] == "empty"
    current = action("card", start=True)
    assert current["card"]["state"]["turns"][-1]["field"] == "main_products"
    assert "main_products" in client.sent[-1]["remaining"]
    assert "虚构路" not in json.dumps(client.sent, ensure_ascii=False)
    current = action("answer", selected=["甲", "乙"])
    assert current["card"]["state"]["turns"][-1]["field"] == "feature_details"
    value, second = current["card"]["state"]["values"]
    assert second["text"] == "乙"
    assert current["card"]["result"]["fields"][3]["text"] == "甲、乙"
    current = action("value", vid=second["id"], do="remove")
    assert value["status"] == "confirmed" and value["text"] == "甲" and value["basis"] == "甲"
    assert current["card"]["result"]["fields"][3]["status"] == "confirmed"
    with pytest.raises(ValueError):
        action("value", vid=value["id"], do="edit", text="")
    assert current["card"]["result"]["fields"][3]["text"] == "甲"
    assert current["card"]["result"]["pending_count"] == 0
    for field in ("brand_features", "target_customers", "average_order_value", "brand_positioning"):
        current = action("answer", skip=True)
        assert current["card"]["state"]["turns"][-1]["field"] == field
    current = action("answer", skip=True)
    assert current["card"]["state"]["finished"]
    assert current["card"]["state"]["skipped"] == ["feature_details", "brand_features", "target_customers",
                                                    "average_order_value", "brand_positioning"]
    assert current["card"]["result"]["fields"][5]["status"] == "empty"
    with pytest.raises(Stale):
        action("answer", skip=True, card_version="outdated")
    current = action("value", vid=value["id"], do="remove")
    assert current["card"]["result"]["fields"][3]["status"] == "empty"
    assert [r["pending"] for r in ws.action("sessions", {})["sessions"]] == [0]
    assert (tmp_path / "cards" / f"{sid}.json").exists()
    ws.action("delete", {"id": sid})
    assert not list((tmp_path / "cards").glob("*.json"))
