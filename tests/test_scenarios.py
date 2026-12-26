"""Replay *scripted* replies through the actual engine. No LLM or user trial.

Run from the project root with python -m tests.test_scenarios to retain the
offline evidence. The normal pytest run writes only to an isolated directory.
"""

import json
from pathlib import Path
from string import Template
from tempfile import TemporaryDirectory

import pytest

from brand_intake.engine import Engine
from brand_intake.model_client import ModelReply


FIXTURES = Path(__file__).parent / "fixtures"
CASES = {c["id"]: c for c in json.loads((FIXTURES / "cases.json").read_text("utf-8"))}
REPLIES = json.loads((FIXTURES / "offline_replies.json").read_text("utf-8"))


class ScriptedClient:
    model = "offline-scripted"

    def complete(self, system, user):
        assert not self.called, "Unexpected retry with a valid scripted reply"
        self.called = True
        payload = json.loads(user)
        assert payload["input"]["text"] == self.text
        sent = system + json.dumps({k: v for k, v in payload.items() if k != "input"}, ensure_ascii=False)
        sent += json.dumps({k: v for k, v in payload["input"].items() if k != "text"}, ensure_ascii=False)
        # A check that is itself part of the merchant's words may echo back inside the profile's evidence.
        merchant_words = {c["expect"] for case in CASES.values() for c in case["checks"]
                         if any(c["expect"] in t for t in case["turns"])}
        for case in CASES.values():
            for check in case["checks"]:
                assert check["expect"] not in system
                assert check["expect"] in merchant_words or check["expect"] not in sent
            assert all(t not in system for t in case["turns"])
        return ModelReply(content=self.reply, model=self.model, usage={})


class Replay:
    def __init__(self, key, root):
        self.key = key
        self.client = ScriptedClient()
        self.engine = Engine(root=root, client=self.client)
        self.p = self.engine.create_session()
        self.events = []

    def turn(self, **refs):
        n = len(self.events)
        text = CASES[self.key]["turns"][n]
        self.client.text = text
        self.client.called = False
        # Placeholders stand for stable IDs generated during *this* run.
        script = json.dumps(REPLIES[self.key][n], ensure_ascii=False)
        self.client.reply = Template(script).substitute(refs)
        self.p = self.engine.ingest(self.p.id, text)
        assert self.client.called or self.p.stopped
        assert len(self.p.clarifications) <= 1 and len(self.p.suggestions) <= 3
        self.events.append({
            "input": text,
            "scripted_reply": json.loads(self.client.reply) if self.client.called else None,
            "state_after_input": self.p.model_dump(mode="json", include={
                "businesses", "facts", "questions", "suggestions", "clarifications", "stopped"
            }),
            "scripted_user_operations": [],
        })

    def review(self, action, *ids):
        ops = [{"action": action, "id": i} for i in ids]
        self.p = self.engine.review(self.p.id, ops)
        self.events[-1]["scripted_user_operations"].extend(ops)

    def confirm_initial(self):
        self.review("confirm", "all")
        # Some concrete claims require a separate choice even when unambiguous.
        for f in self.p.entries:
            if f.status == "pending" and f.individual and f.scope and not f.issue and not f.replaces:
                self.review("confirm", f.id)

    def business(self, name):
        [item] = [b for b in self.p.businesses if b.name == name]
        return item.id

    def fact(self, value, status="confirmed"):
        [item] = [f for f in self.p.facts if f.value == value and f.status == status]
        return item

    def export(self, scope="*"):
        return self.engine.export_profile(self.p.id, scope=scope)

    def values(self, scope="*"):
        return {f["value"] for f in self.export(scope)["facts"]}

    def grant(self):
        self.review("public", *(f.id for f in [*self.p.facts, *self.p.questions]
                                if f.status == "confirmed" and f.visibility == "unknown"))

    def verify_and_collect(self):
        assert [e["input"] for e in self.events] == CASES[self.key]["turns"]
        assert self.engine.get_profile(self.p.id) == self.p
        inputs = {i.id: i.text for i in self.p.inputs}
        for f in [*self.p.facts, *self.p.questions]:
            assert f.evidence
            for ev in f.evidence:
                assert ev.quote and ev.quote in inputs[ev.input_id]
        return {
            "mode": "offline_scripted",
            "notice": "虚构资料，脚本提供模型回复和复核操作。仅验证程序行为，未调用真实模型。",
            "model_api_calls": 0,
            "case": self.key,
            "turns": self.events,
            "internal": self.engine.export_profile(self.p.id, purpose="internal"),
            "public": self.export(),
            "scoped": {b.id: self.export(b.id) for b in self.p.businesses if b.status == "confirmed"},
        }


def breakfast(r):
    r.turn()
    assert r.p.suggestions and not r.p.facts and not r.p.questions
    r.confirm_initial()
    milk = r.business("豆浆")
    r.turn(milk=milk)
    r.confirm_initial()
    meat = r.business("肉包")
    assert not r.values() and not r.export()["questions"]
    r.grant()
    assert r.values(milk) == {"早上现磨"}
    assert r.values(meat) == {"一般六点半第一笼", "卖完就不蒸了", "九点说不准"}
    assert not r.values(r.business("包子"))
    assert not r.export(milk)["questions"]
    assert [q["value"] for q in r.export(meat)["questions"]] == ["九点还有没有肉包"]
    assert not r.p.suggestions
    old = r.export()
    r.turn()
    assert r.p.stopped and not r.p.clarifications and not r.p.suggestions
    assert r.export() == old


def photography(r):
    r.turn()
    assert len(r.p.clarifications) == 1
    r.confirm_initial()
    home, studio = r.business("上门拍摄"), r.business("棚拍")
    unclear = r.fact("选完一般七个工作日", "pending")
    assert unclear.issue and unclear.scope is None and not r.values()
    r.turn(home=home, studio=studio, unclear=unclear.id)
    r.confirm_initial()
    assert r.fact(unclear.value, "superseded").id == unclear.id
    assert not r.p.clarifications
    r.grant()
    old = r.fact("3 个工作日")
    assert old.scope == studio and old.qualifiers == {"起算": "选片后"}
    assert r.values(studio) == {old.value}
    assert r.fact("7 个工作日").qualifiers["交付物"] == "精修电子片"
    r.turn(studio=studio, old=old.id)
    new = r.fact("4 个工作日", "pending")
    assert new.replaces == old.id
    assert not r.values(studio) and r.values(home) == {"7 个工作日"}
    r.review("confirm", new.id)
    assert not r.values(studio)
    assert r.fact(old.value, "superseded").id == old.id
    r.grant()
    assert r.values(home) == {"7 个工作日"}
    assert r.values(studio) == {"4 个工作日"}
    assert r.fact(new.value).qualifiers == {"起算": "选片后"}
    assert "精修电子片" not in json.dumps(r.export(studio), ensure_ascii=False)
    assert r.values() == r.values([home, studio])


def manufacturing(r):
    r.turn()
    assert len(r.p.clarifications) == 1
    r.confirm_initial()
    bracket = r.business("6061 铝支架")
    quantity = r.fact("20 件")
    assert quantity.kind == "case" and quantity.scope == bracket
    tolerance, duration = r.fact("±0.05 mm", "pending"), r.fact("五天", "pending")
    assert tolerance.issue and duration.issue
    r.turn(bracket=bracket, tolerance=tolerance.id, duration=duration.id)
    r.confirm_initial()
    requirement, sample = r.fact("±0.05 mm"), r.fact("五天")
    assert requirement.kind == "requirement"
    assert requirement.qualifiers == {"依据": "图纸要求", "限制": "没有实测数据"}
    assert sample.kind == "case"
    assert sample.qualifiers == {"范围": "那次确认图纸到寄样", "限制": "不是常规交期"}
    r.grant()
    assert r.values(bracket) == {"20 件", "±0.05 mm", "五天"}
    r.turn(quantity=quantity.id, requirement=requirement.id, sample=sample.id)
    for f in (quantity, requirement, sample):
        assert r.fact(f.value).visibility == "private"
    for scope in ("*", bracket, None):
        pack = r.export(scope)
        assert not pack["facts"] and not pack["questions"]
        payload = json.dumps(pack, ensure_ascii=False)
        assert all(s not in payload for s in ("6061", "20 件", "0.05", "五天", "内部参考"))


def rental(r):
    r.turn()
    r.confirm_initial()
    telescope, tripod = r.business("望远镜"), r.business("三脚架")
    r.turn(telescope=telescope, tripod=tripod)
    r.confirm_initial()
    r.grant()
    assert r.values(telescope) == {"不寄送，只能到店自取", "每天 40 元"}
    assert r.values(tripod) == {"可以寄送", "每天 12 元"}
    assert r.fact("每天 12 元").qualifiers == {"条件": "不限租期"}
    old = r.fact("每天 12 元")
    r.turn(old=old.id, tripod=tripod)
    assert r.values(tripod) == {"可以寄送"}
    new = r.fact("每天 15 元", "pending")
    assert new.replaces == old.id
    r.review("confirm", new.id)
    r.grant()
    assert r.fact(old.value, "superseded").id == old.id
    assert r.fact(new.value).qualifiers == {"条件": "租期不限"}
    assert r.fact("每天 40 元").qualifiers == {"条件": "租满 3 天"}
    assert r.values(telescope) == {"不寄送，只能到店自取", "每天 40 元"}
    assert r.values(tripod) == {"可以寄送", "每天 15 元"}
    assert not r.values(None)


SCENARIOS = {"A": breakfast, "B": photography, "C": manufacturing, "D": rental}


def replay(key, root):
    r = Replay(key, root)
    SCENARIOS[key](r)
    return r.verify_and_collect()


@pytest.mark.parametrize("key", SCENARIOS)
def test_offline_scenario(key, tmp_path):
    replay(key, tmp_path)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("请勿关闭 Python 断言。")
    output = Path("outputs/offline")
    output.mkdir(parents=True, exist_ok=True)
    for case_id in SCENARIOS:
        with TemporaryDirectory(dir=output) as tmp:
            evidence = replay(case_id, Path(tmp))
        dest = output / f"{case_id}.json"
        dest.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{dest}  offline scripted replay OK, real API calls: 0")
