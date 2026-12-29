"""Offline failures observed when a small model mixes source and scope IDs."""
import json

from brand_intake.engine import Engine
from brand_intake.model_client import ModelReply


class Replies:
    def __init__(self, *rows):
        self.rows = iter(rows)

    def complete(self, system, user):
        return ModelReply(json.dumps({"rows": next(self.rows)}, ensure_ascii=False))


def row(source, scope, value, label="经营项目", **extra):
    return dict(source=source, scope=scope, value=value, label=label, **extra)


def test_attributes_follow_named_subjects_and_not_the_order_of_clicks(tmp_path):
    engine = Engine(tmp_path, Replies([
        row("S1", "+外套", "外套"),
        row("S2", "+棉布", "棉布", "面料"),
        row("S3", "S3", "皮革", "面料"),
        row("S4", "S4", "可以刺绣"),
    ]))
    sid = engine.create_session().id
    p = engine.ingest(sid, "帽子、外套、背包。外套和帽子主要是棉布的，背包有皮革款。部分可以刺绣。",
                      interview=True, question="主要卖哪些商品？", hints=["帽子", "外套", "背包"])
    owners = {b.id: b.name for b in p.businesses}
    assert set(owners.values()) == {"帽子", "外套", "背包"}
    assert {(owners[f.scope], f.value) for f in p.facts if f.label == "面料"} == {
        ("帽子", "主要是棉布的"), ("外套", "主要是棉布的"), ("背包", "有皮革款")}
    assert [f.value for f in p.facts if f.scope is None] == ["部分可以刺绣"]
    assert all(f.status == "pending" for f in p.facts)


def test_negative_correction_and_clicked_item_need_review(tmp_path):
    engine = Engine(tmp_path, Replies([
        row("S1", "+清洗", "清洗"), row("S1", "+保养", "保养"),
        row("S2", "rule", "保养不做了", replaces="+保养"),
    ]))
    sid = engine.create_session().id
    p = engine.ingest(sid, "清洗、保养。保养不做了。", interview=True,
                      question="提供什么服务？", hints=["清洗", "保养"])
    assert [f.value for f in p.facts if f.issue] == ["保养", "保养不做了"]
    assert [f.value for f in p.facts if not f.issue] == ["清洗"]
    assert not engine.export_profile(sid)["facts"]


def test_named_subject_and_continuation_keep_restrictions(tmp_path):
    engine = Engine(tmp_path, Replies([
        row("S2", "region", "本区", "取件范围", kind="rule"),
        row("S3", "delivery_time", "两天内", "取件时间"),
        row("S4", "+送件", "市内", "送件范围", kind="rule"),
    ]))
    sid = engine.create_session().id
    p = engine.ingest(sid, "取件、送件。取件仅限本区，两天内。送件只接市内。",
                      question="有哪些业务？", hints=["取件", "送件"], interview=True)
    owners = {b.id: b.name for b in p.businesses}
    assert [(owners[f.scope], f.value) for f in p.facts if f.label != "经营项目"] == [
        ("取件", "仅限本区"), ("取件", "两天内"), ("送件", "只接市内")]
    assert all(not f.issue and f.value in f.evidence[-1].quote for f in p.facts)


def test_one_selected_method_is_not_distributed_across_products(tmp_path):
    e = Engine(tmp_path, Replies([row("S1", "+夹克", "夹克"), row("S1", "+围巾", "围巾")]))
    sid = e.create_session().id
    e.ingest(sid, "夹克、围巾", interview=True, question="卖什么？", hints=["夹克", "围巾"])
    p = e.ingest(sid, "按需加工", interview=True, question="夹克和围巾怎么购买或定制？", hints=["按需加工"])
    assert not p.facts[-1].scope and p.facts[-1].issue
    p = e.ingest(sid, "围巾", interview=True, question="哪些商品支持按需加工？", hints=["围巾"])
    assert p.facts[-2].status == "superseded"
    assert p.facts[-1].scope == p.businesses[1].id
    assert [ev.quote for ev in p.facts[-1].evidence] == ["按需加工", "围巾"]
