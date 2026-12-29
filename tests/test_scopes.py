"""Offline adversarial examples for the web interview extraction protocol."""
import json

from brand_intake.engine import Engine
from brand_intake.model_client import ModelReply


class Replies:
    def __init__(self, *replies):
        self.replies = iter(replies)

    def complete(self, system, user):
        return ModelReply(json.dumps(next(self.replies), ensure_ascii=False))


def row(source, scope, value):
    return dict(source=source, scope=scope, value=value, label="项目")


def test_only_selected_products_receive_partial_predicate_with_both_sources(tmp_path):
    e = Engine(tmp_path, Replies({"rows": [
        row("S1", "+背包", "背包"), row("S1", "+外套", "外套"), row("S1", "+帽子", "帽子"),
        row("S2", "rule", "支持刺绣"),
    ]}))
    sid = e.create_session().id
    p = e.ingest(sid, "我们卖背包、外套和帽子，有些款式支持刺绣。", interview=True)
    assert [b.name for b in p.businesses] == ["背包", "外套", "帽子"]
    assert p.facts[-1].scope is None and p.facts[-1].issue
    # No more model replies are available. A direct choice must suffice.
    p = e.ingest(sid, "背包、帽子", interview=True, question="哪些商品支持刺绣？", hints=["背包", "帽子"])
    assert p.facts[-3].status == "superseded"
    assert [f.scope for f in p.facts[-2:]] == [p.businesses[i].id for i in (0, 2)]
    for f in p.facts[-2:]:
        assert f.value == "支持刺绣" and f.status == "pending" and not f.issue
        assert [ev.quote for ev in f.evidence] == ["有些款式支持刺绣。", "背包、帽子"]
    assert not e.export_profile(sid)["facts"]


def test_different_staff_cannot_be_assigned_by_order_or_become_new_services(tmp_path):
    e = Engine(tmp_path, Replies(
        {"rows": [row("S1", "+化妆", "化妆"), row("S1", "+造型", "造型"),
                  row("S2", "+小田", "分工"), row("S2", "+小郑", "分工")]},
        {"rows": [row("S1", "B1", "造型"), row("S2", "B2", "化妆")],
         "resolved": ["F1"], "withhold": ["F2"]},
    ))
    sid = e.create_session().id
    p = e.ingest(sid, "我们做化妆和造型，小田和小郑各管一项。", interview=True)
    assert [b.name for b in p.businesses] == ["化妆", "造型"]
    assert p.facts[-1].scope == "brand" and p.facts[-1].value == "小田和小郑各管一项"
    p = e.ingest(sid, "小田负责造型，小郑负责化妆。", interview=True, question="两个人分别负责什么？")
    assert [(f.scope, f.value) for f in p.facts[-2:]] == [
        (p.businesses[1].id, "小田负责造型"), (p.businesses[0].id, "小郑负责化妆")]
    assert all(f.status == "pending" and f.visibility == "unknown" for f in p.entries)


def test_selected_objects_and_details_keep_separate_evidence(tmp_path):
    e = Engine(tmp_path, Replies(
        {"rows": [row("S1", "+帆布包", "帆布包"), row("S1", "+手套", "手套"),
                  row("S2", "+商品", "可以加印")]},
        {"rows": [row("S1", "?", "加印"), row("S2", "B1", "帆布包可印图案"),
                  row("S2", "B2", "帆布包可印图案"),
                  row("S3", "B2", "手套只能印文字")]},
    ))
    sid = e.create_session().id
    e.ingest(sid, "我们卖帆布包和手套，部分商品可以加印。", interview=True)
    p = e.ingest(sid, "帆布包、手套。帆布包可印图案，手套只能印文字。", interview=True,
                 question="哪些商品支持加印？", hints=["帆布包", "手套"])
    assert len(p.businesses) == 2 and p.facts[2].status == "superseded"
    assert [f.evidence[-1].quote for f in p.facts[3:]] == ["帆布包可印图案，", "手套只能印文字。"]
    assert all(f.evidence[0].quote == "部分商品可以加印。" for f in p.facts[3:])


def test_typed_partial_answer_keeps_the_details_and_does_not_repeat_the_question(tmp_path):
    e = Engine(tmp_path, Replies(
        {"rows": [row("S1", "+大号", "大号"), row("S1", "+小号", "小号"),
                  row("S2", "?", "部分可以印图案")]},
        {"rows": [row("S1", "B1", "大号"), row("S2", "B1", "大号能印正反面"),
                  row("S3", "B2", "小号只能印正面")]},
    ))
    sid = e.create_session().id
    e.ingest(sid, "我们有大号和小号，部分可以印图案。", interview=True)
    p = e.ingest(sid, "大号和小号能印，大号能印正反面，小号只能印正面。", interview=True,
                 question="哪些可以印图案？")
    assert p.facts[2].status == "superseded"
    assert [f.value for f in p.facts[3:]] == ["大号能印正反面", "小号只能印正面"]


def test_variant_selection_only_applies_to_the_question_subject(tmp_path):
    from brand_intake.interview import propose
    e = Engine(tmp_path, Replies({"rows": [row("S1", "+背包", "背包"), row("S1", "+挎包", "挎包"),
                                           row("S2", "+复古", "复古")]}))
    sid = e.create_session().id
    p = e.ingest(sid, "我们卖背包和挎包，有复古、简约和运动的。", interview=True)
    client = Replies({"question": "挎包有复古、简约和运动风格吗？", "scope": "B2", "choices": ["商务"]})
    client.model = "offline"
    g = propose(client, p)
    assert g["question"] == "挎包有哪些风格？"
    assert [c["text"] for c in g["choices"]] == ["复古", "简约", "运动"]
    p = e.ingest(sid, "复古、简约", question=g["question"], hints=["复古", "简约", "挎包"], interview=True)
    assert p.facts[-1].scope == p.businesses[1].id and p.facts[-1].value == "复古、简约"
    assert p.facts[-1].status == "pending" and p.facts[-2].individual

