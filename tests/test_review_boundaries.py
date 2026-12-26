"""Offline contracts for local review, publication and recovery. All data are fictional."""
import json

import pytest

from brand_intake.engine import Engine


@pytest.fixture
def shop(tmp_path):
    engine = Engine(root=tmp_path, max_calls=0)
    sid = engine.create_session("不公开的工作室称呼").id
    first = engine.add_business(sid, "装帧").businesses[-1].id
    second = engine.add_business(sid, "装帧复原").businesses[-1].id
    return engine, sid, first, second


def decide(engine, sid, *choices):
    return engine.review(sid, [{"action": action, "id": key} for action, key in choices])


def publish(engine, sid, key):
    return decide(engine, sid, ("confirm", key), ("public", key))


def values(engine, sid, scope=None):
    # The fixtures using this helper have at most one published fact per scope.
    # Detect a leaked older revision before a dict conversion can hide it.
    facts = engine.export_profile(sid, scope=scope)["facts"]
    assert len({f["scope"] for f in facts}) == len(facts)
    return {f["scope"]: f["value"] for f in facts}


def test_similar_business_names_same_label_and_opt_in_multiple_scopes(shop):
    e, sid, a, b = shop
    common = e.add_fact(sid, "brand", "接待方式", "预约到店").facts[-1]
    first = e.add_fact(sid, a, "周期", "2 天", kind="usual_practice",
                       qualifiers={"起算点": "定稿后"}).facts[-1]
    second = e.add_fact(sid, b, "周期", "3 周", kind="case",
                        qualifiers={"条件": "仅此单"}).facts[-1]
    assert first.id != second.id
    decide(e, sid, ("confirm", "all"))
    for fact in [common, first, second]:
        decide(e, sid, ("public", fact.id))

    expected = {"brand": "预约到店"}
    assert values(e, sid) == expected == values(e, sid, [])
    assert values(e, sid, a) == {**expected, a: "2 天"}
    assert values(e, sid, b) == {**expected, b: "3 周"}
    assert values(e, sid, [b, a]) == values(e, sid, "*") == {**expected, a: "2 天", b: "3 周"}
    packet = e.export_profile(sid, scope=b)
    assert packet["businesses"] == [{"id": b, "name": "装帧复原"}]
    record, = [f for f in packet["facts"] if f["scope"] == b]
    assert record["qualifiers"] == {"条件": "仅此单"} and record["kind"] == "case"
    assert "定稿后" not in json.dumps(packet, ensure_ascii=False)
    with pytest.raises(ValueError):
        e.export_profile(sid, scope=[a, "b_0000000000000000"])


def test_distinct_conditions_under_one_label_survive_but_exact_duplicates_do_not(shop):
    e, sid, a, _ = shop
    first = e.add_fact(sid, a, "周期", "5 天", qualifiers={"条件": "普通材料"}).facts[-1]
    second = e.add_fact(sid, a, "周期", "9 天", qualifiers={"条件": "特殊材料"}).facts[-1]
    publish(e, sid, first.id)
    publish(e, sid, second.id)
    before = e.get_profile(sid)
    with pytest.raises(ValueError):
        e.add_fact(sid, a, "周期", "5 天", qualifiers={"条件": "普通材料"})
    assert e.get_profile(sid) == before
    visible = e.export_profile(sid, a)["facts"]
    assert len(visible) == 2
    assert {(row["qualifiers"]["条件"], row["value"]) for row in visible} == {
        ("普通材料", "5 天"), ("特殊材料", "9 天"),
    }


def test_confirmation_private_unknown_rejected_and_deleted_never_grant_publication(shop):
    e, sid, a, _ = shop
    pending = e.add_fact(sid, a, "方案", "个别议价").facts[-1]
    assert pending.status == "pending" and pending.visibility == "unknown"
    with pytest.raises(ValueError):
        decide(e, sid, ("public", pending.id))
    decide(e, sid, ("private", pending.id), ("confirm", "all"))
    saved = e.get_profile(sid).facts[0]
    assert saved.status == "confirmed" and saved.visibility == "private"
    assert values(e, sid, "*") == {}
    decide(e, sid, ("unknown", saved.id))
    assert values(e, sid, "*") == {}
    decide(e, sid, ("public", saved.id))
    assert values(e, sid, a) == {a: "个别议价"}
    decide(e, sid, ("private", saved.id))
    rejected = e.add_fact(sid, a, "备注", "候选已拒绝").facts[-1]
    unknown = e.add_fact(sid, a, "备注", "仅核对过内容").facts[-1]
    removed = e.add_fact(sid, a, "备注", "后来删除").facts[-1]
    decide(e, sid, ("reject", rejected.id), ("confirm", "all"), ("delete", removed.id))
    e.add_fact(sid, a, "备注", "新候选")
    assert e.export_profile(sid, "*")["businesses"] == []
    assert values(e, sid, "*") == {}
    states = {f.id: f.status for f in e.get_profile(sid).facts}
    assert states[unknown.id] == "confirmed" and states[rejected.id] == "rejected"
    assert states[removed.id] == "deleted"
    for key in [rejected.id, removed.id]:
        with pytest.raises(ValueError):
            decide(e, sid, ("confirm", key))


def test_public_packet_contains_only_authorized_fields_and_source_ids(shop):
    e, sid, a, b = shop
    private = e.add_fact(sid, b, "登记编号", "绝不外发的编号").facts[-1]
    decide(e, sid, ("private", private.id), ("confirm", private.id))
    visible = e.add_fact(sid, a, "预约", "每月开放一次").facts[-1]
    publish(e, sid, visible.id)
    question = e.add_fact(sid, a, "实际问题", "可以带样品吗？", kind="customer_question").questions[-1]
    publish(e, sid, question.id)

    packet = e.export_profile(sid, scope="*")
    assert [f["id"] for f in packet["facts"]] == [visible.id]
    assert [q["id"] for q in packet["questions"]] == [question.id]
    assert packet["facts"][0]["source_ids"] == [visible.evidence[0].input_id]
    assert packet["brand"]["name"] is None
    internal = e.export_profile(sid, purpose="internal")
    assert internal["history"] and internal["inputs"] and internal["facts"][0]["evidence"]
    text = json.dumps(packet, ensure_ascii=False)
    for hidden in ("绝不外发的编号", "不公开的工作室称呼", "装帧复原", private.id,
                   private.evidence[0].input_id, '"history"', '"inputs"', '"evidence"', '"quote"',
                   '"suggestions"', '"clarifications"', '"notices"', '"aliases"'):
        assert hidden not in text
    with pytest.raises(ValueError):
        e.export_profile(sid, scope=a, purpose="internal")


@pytest.mark.parametrize("action, target", [("confirm", "missing"), ("public", "all"), ("bad", "missing")])
def test_invalid_last_decision_rolls_back_the_entire_batch_and_history(shop, action, target):
    e, sid, a, _ = shop
    fact = e.add_fact(sid, a, "接单", "需现场评估").facts[-1]
    before = e.store.path(sid).read_bytes()
    with pytest.raises(ValueError):
        decide(e, sid, ("confirm", fact.id), ("public", fact.id), (action, target))
    assert e.store.path(sid).read_bytes() == before
    assert e.get_profile(sid).facts[0].status == "pending"
    assert values(e, sid, "*") == {}


def test_two_reviewers_cannot_fork_or_approve_stale_revisions(shop):
    e, sid, a, b = shop
    other = Engine(root=e.root, max_calls=0)
    old = e.add_fact(sid, a, "费用", "84 元").facts[-1]
    stable = e.add_fact(sid, b, "费用", "129 元").facts[-1]
    publish(e, sid, old.id)
    original = publish(e, sid, stable.id)

    first = e.edit_fact(sid, old.id, value="90 元").facts[-1]
    assert values(other, sid, "*") == {b: "129 元"}
    with pytest.raises(ValueError):
        other.edit_fact(sid, old.id, value="并行旧分支")
    with pytest.raises(ValueError):
        decide(other, sid, ("confirm", old.id))
    latest = other.edit_fact(sid, first.id, value="96 元").facts[-1]
    with pytest.raises(ValueError):
        decide(e, sid, ("confirm", first.id))
    with pytest.raises(ValueError):
        e.edit_fact(sid, old.id, value="隔代旧分支")
    decide(e, sid, ("confirm", "all"))
    assert e.get_profile(sid).facts[-1].status == "pending"
    assert latest.replaces == first.id and first.replaces == old.id
    assert latest.revision == 3 and len(latest.evidence) == 3
    p = decide(e, sid, ("confirm", latest.id))
    assert [f.status for f in p.facts if f.scope == a] == ["superseded", "superseded", "confirmed"]
    assert values(e, sid, "*") == {b: "129 元"}
    decide(other, sid, ("public", latest.id))
    assert values(e, sid, "*") == {a: "96 元", b: "129 元"}
    decide(e, sid, ("delete", latest.id))
    assert values(other, sid, "*") == {b: "129 元"}
    assert e.get_profile(sid).facts[1] == original.facts[1]


def test_deleting_an_ancestor_withdraws_even_a_twice_edited_candidate(shop):
    e, sid, a, _ = shop
    old = e.add_fact(sid, a, "安排", "每周三").facts[-1]
    publish(e, sid, old.id)
    v2 = e.edit_fact(sid, old.id, value="每周四").facts[-1]
    v3 = e.edit_fact(sid, v2.id, value="每周五").facts[-1]
    p = decide(e, sid, ("delete", old.id))
    assert [f.status for f in p.facts] == ["deleted", "superseded", "rejected"]
    for key in [old.id, v2.id, v3.id]:
        with pytest.raises(ValueError):
            decide(e, sid, ("confirm", key))
    assert values(e, sid, "*") == {}


def test_rejected_revision_does_not_restore_old_public_value_automatically(shop):
    e, sid, a, _ = shop
    old = e.add_fact(sid, a, "门槛", "需要样本").facts[-1]
    publish(e, sid, old.id)
    pending = e.edit_fact(sid, old.id, value="不需要样本").facts[-1]
    decide(e, sid, ("reject", pending.id), ("confirm", "all"))
    assert values(e, sid, a) == {}
    decide(e, sid, ("confirm", old.id))
    assert values(e, sid, a) == {}
    decide(e, sid, ("public", old.id))
    assert values(e, sid, a) == {a: "需要样本"}


def test_move_and_business_rename_require_new_consent_and_omit_old_alias(shop):
    e, sid, a, b = shop
    original = e.add_fact(sid, a, "范围", "仅本区").facts[-1]
    publish(e, sid, original.id)
    moved = e.edit_fact(sid, original.id, scope=b).facts[-1]
    assert values(e, sid, "*") == {}
    publish(e, sid, moved.id)
    assert values(e, sid, a) == {} and values(e, sid, b) == {b: "仅本区"}
    e.rename_business(sid, b, "旧书修复")
    assert values(e, sid, "*") == {}
    decide(e, sid, ("public", moved.id))
    packet = e.export_profile(sid, b)
    assert packet["businesses"] == [{"id": b, "name": "旧书修复"}]
    assert "装帧复原" not in json.dumps(packet, ensure_ascii=False)


@pytest.mark.parametrize("damage", ["truncated", "missing_history", "missing_fact_id", "bad_evidence"])
def test_invalid_file_never_regenerates_identity_or_replaces_the_original(shop, damage):
    e, sid, a, _ = shop
    p = e.add_fact(sid, a, "说明", "请带样本")
    path = e.store.path(sid)
    raw = p.model_dump(mode="json")
    if damage == "missing_history":
        del raw["history"]
    elif damage == "missing_fact_id":
        del raw["facts"][0]["id"]
    elif damage == "bad_evidence":
        raw["facts"][0]["evidence"][0]["quote"] = "不是原文"
    damaged = b'{"brand":' if damage == "truncated" else json.dumps(raw).encode()
    path.write_bytes(damaged)
    for operation in [e.get_profile, e.resume, e.stop]:
        with pytest.raises(ValueError):
            operation(sid)
        assert path.read_bytes() == damaged


def test_failed_atomic_replace_keeps_old_file_and_cleans_temporary_copy(shop, monkeypatch):
    e, sid, a, _ = shop
    before = e.store.path(sid).read_bytes()

    def fail_replace(*args):
        raise OSError("替换文件失败")

    with monkeypatch.context() as patch:
        patch.setattr("brand_intake.store.os.replace", fail_replace)
        with pytest.raises(OSError, match="替换文件失败"):
            e.add_fact(sid, a, "说明", "未保存的修改")
    assert e.store.path(sid).read_bytes() == before
    assert not list(e.store.path(sid).parent.glob("*.tmp"))
    assert Engine(root=e.root).resume(sid).facts == []


def test_interrupted_turn_keeps_raw_input_history_and_last_valid_profile(shop, monkeypatch):
    e, sid, a, _ = shop
    fact = e.add_fact(sid, a, "方式", "按次预约").facts[-1]
    baseline = publish(e, sid, fact.id)

    def interrupt(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(e, "_call", interrupt)
    with pytest.raises(KeyboardInterrupt):
        e.ingest(sid, "这次我想增加一种接待方式。", business_id=a)
    resumed = Engine(root=e.root, max_calls=0)
    p = resumed.resume(sid)
    assert p.inputs[-1].text == "这次我想增加一种接待方式。"
    assert p.inputs[-1].status == "failed" and p.inputs[-1].business_id == a
    assert p.facts == baseline.facts
    assert p.history[:len(baseline.history)] == baseline.history
    assert resumed.resume(sid) == p
    assert values(resumed, sid, "*") == {a: "按次预约"}
