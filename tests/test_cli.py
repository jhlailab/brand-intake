"""Offline tests using the actual command parser, JSON store and exports."""
import io
import json
import sys

import pytest

from brand_intake.cli import Shell, main
from brand_intake.engine import Engine
from brand_intake.model_client import ModelReply


def session(monkeypatch, root, *lines, options=()):
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(lines) + "\n"))
    return main(["--data-dir", str(root), *options])


def test_manual_session_scope_files_and_resume(tmp_path, monkeypatch, capsys):
    assert session(
        monkeypatch, tmp_path,
        "/business 清洗", "/business 加固",
        "/add 1 费用 每次 50 元", "/add 2 费用 按材料核价",
        "/add brand 内部备注 不对外提供办公室地址",
        "/confirm all", "/public 3 4", "/private 5",
        "/export 1", "/export internal", "/quit", options=("--brand", "小巷工作间"),
    ) == 0
    out = capsys.readouterr().out
    assert "操作未完成" not in out
    assert "会话已保存" in out and "待确认候选" in out
    e = Engine(root=tmp_path)
    sid, = e.list_sessions()
    profile = e.get_profile(sid)
    assert profile.stopped
    public, = (tmp_path / "exports").glob("public-*.json")
    internal, = (tmp_path / "exports").glob("internal-*.json")
    text = public.read_text(encoding="utf-8")
    assert "每次 50 元" in text and "按材料核价" not in text
    assert "办公室地址" not in text and "小巷工作间" not in text
    assert json.loads(internal.read_text(encoding="utf-8"))["inputs"]
    assert session(monkeypatch, tmp_path, options=("--list",)) == 0
    assert sid in capsys.readouterr().out
    assert session(
        monkeypatch, tmp_path, "/brand-public", "/history", "/export *",
        options=("--session", sid),
    ) == 0  # EOF must also end cleanly.
    assert e.list_sessions() == [sid]
    assert e.get_profile(sid).brand.public
    assert len(list((tmp_path / "exports").glob("public-*.json"))) == 2


def test_number_selects_before_confirmation_and_visibility_is_separate(tmp_path, monkeypatch):
    engine = Engine(root=tmp_path)
    shell = Shell(engine, engine.create_session(), tmp_path)
    shell.run_line("/add brand 营业安排 提前预约")
    key = shell.rows["1"]
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n1\n"))
    shell.run_line("1")  # Cancel without changing the pending candidate.
    assert shell._items()[key].status == "pending"
    shell.run_line("1")  # Explicitly choose 确认属实.
    assert shell._items()[key].status == "confirmed"
    assert shell._items()[key].visibility == "unknown"
    shell.run_line("/business 特殊预约")
    shell.run_line("/public 1")
    assert shell._items()[key].visibility == "public"
    shell.run_line("/unknown " + key)
    assert shell._items()[key].visibility == "unknown"


def test_errors_leave_session_usable_and_never_grant_all(tmp_path, monkeypatch, capsys):
    assert session(
        monkeypatch, tmp_path, "/help", "/bad", "/add", "/business 样品预订",
        "/add 1 门槛 无", "/qual 2 []", "/qual 2 非JSON", "/kind 2 无此类型",
        "/why 2", "/show", "/confirm all", "/public all", "/public 9999",
        "/skip", "/quit",
    ) == 0
    out = capsys.readouterr().out
    assert out.count("操作未完成") == 7
    assert "会话已保存" in out
    e = Engine(root=tmp_path)
    fact, = e.get_profile(e.list_sessions()[0]).facts
    assert fact.status == "confirmed" and fact.visibility == "unknown"


def test_missing_config_retains_input_and_allows_manual_commands(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    for name in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert session(
        monkeypatch, tmp_path, "我营业到晚上九点。", "/business 手动业务", "/quit"
    ) == 0
    out = capsys.readouterr().out
    assert "操作未完成" in out and "/retry" in out
    e = Engine(root=tmp_path)
    p = e.get_profile(e.list_sessions()[0])
    assert any(i.text == "我营业到晚上九点。" and i.status == "failed" for i in p.inputs)
    assert p.businesses[0].name == "手动业务"


def test_cli_revision_requires_fresh_review_and_revokes_old_export(tmp_path):
    e = Engine(root=tmp_path)
    shell = Shell(e, e.create_session(), tmp_path)
    for line in ("/business 现场调试", "/add 1 费用 100 元", "/confirm all", "/public 2"):
        shell.run_line(line)
    sid = shell.profile.id
    scope = shell.rows["1"]

    def visible():
        return json.dumps(e.export_profile(sid, scope=scope), ensure_ascii=False)

    assert "100 元" in visible()
    shell.run_line("/edit 2 180 元")
    assert "100 元" not in visible() and "180 元" not in visible()
    replacement, = [f for f in shell.profile.facts if f.status == "pending"]
    shell.run_line("/confirm " + replacement.id)
    assert "180 元" not in visible()
    shell.run_line("/public " + replacement.id)
    assert "180 元" in visible() and "100 元" not in visible()
    shell.run_line("/delete " + replacement.id)
    assert "180 元" not in visible() and "100 元" not in visible()


def test_input_forwarding_keeps_scope_and_literal_content(tmp_path, monkeypatch):
    e = Engine(root=tmp_path)
    shell = Shell(e, e.create_session(), tmp_path)
    shell.run_line("/business 新方案")
    calls = []

    def ingest(sid, text, business_id=None):
        calls.append((sid, text, business_id))
        return e.get_profile(sid)

    monkeypatch.setattr(e, "ingest", ingest)
    shell.run_line("/for 1 需要提前 2 天申请")
    shell.run_line("/say 2")
    shell.run_line("/say /quit")
    sid = shell.profile.id
    assert calls == [(sid, "需要提前 2 天申请", shell.rows["1"]), (sid, "2", None), (sid, "/quit", None)]
    with pytest.raises(ValueError):
        shell.run_line("/for 3 此消息不应提交")
    assert len(calls) == 3


def test_offline_candidate_shows_quote_and_keeps_suggestion_separate(tmp_path, capsys):
    class Scripted:
        model = "offline-test"

        def complete(self, system, user):
            return ModelReply(json.dumps({
                "business_candidates": [{"ref": "tmp1", "name": "预约咨询", "quote": "预约咨询"}],
                "fact_operations": [{
                    "op": "add", "scope": "tmp1", "label": "接待时段", "value": "仅周四",
                    "kind": "rule", "quote": "预约咨询仅周四接待",
                }],
                "suggestions": ["客户一般从哪里预约？"], "next_action": "suggest",
            }, ensure_ascii=False), model=self.model)

    e = Engine(root=tmp_path, client=Scripted())
    shell = Shell(e, e.create_session(), tmp_path)
    shell.run_line("预约咨询仅周四接待。")
    rendered = capsys.readouterr().out
    assert "待确认候选" in rendered and "原话「预约咨询仅周四接待」" in rendered
    assert "客户一般从哪里预约？" in rendered
    assert len(shell.profile.facts) == 1 and shell.profile.questions == []
    shell.run_line("/skip")
    assert "客户一般从哪里预约？" not in capsys.readouterr().out
