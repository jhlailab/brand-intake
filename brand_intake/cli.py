"""Chinese terminal interface. All changes go through the same Engine as the API."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

from .engine import Engine
from .schemas import Profile
from .store import atomic_json


KINDS = {
    "usual_practice": "通常做法", "rule": "规则", "case": "单次案例",
    "requirement": "要求", "result": "实际结果", "other": "其他",
    "customer_question": "顾客提问",
}
VISIBILITY = {"public": "允许公开", "private": "仅内部", "unknown": "未授权"}
HELP = """直接写一句经营情况即可。自然语言会发给已配置的模型，手动命令无需模型。
  /for 业务号 原话       指明本次输入的业务。/say 原话 可输入纯数字或以 / 开头的文字。
  /show   /why 条目号   /history   /retry 输入ID   /skip   /quit
  /business 名称        添加业务。/rename 业务号 新名称
  /brand 名称           设置内部品牌名。/brand-public 或 /brand-private 改变授权。
  /add 业务号 标签 内容  添加待核对的事实。业务号写 brand 表示品牌通用。
  /edit 事实号 新内容    /label 事实号 新标签    /move 事实号 业务号或brand
  /kind 事实号 类型      支持通常做法、规则、单次案例、要求、实际结果、其他、顾客提问。
  /qual 事实号 JSON对象  替换限定条件，键和值都用双引号。{} 表示清空。
  /confirm 条目号…      确认属实。/confirm all 跳过歧义和需单独核对的项，不授权公开。
  /reject 条目号…       拒绝候选。/delete 事实号 删除事实并保留历史。
  /public 事实号        允许公开该事实及相关业务名。/private 事实号 仅内部。
  /unknown 事实号       撤回公开授权，设为未决定。
  /export               仅导出已授权的品牌通用资料。/export 业务号… 按范围导出。
  /export *             导出所有可公开资料。/export internal 含原文、私密资料及历史。
序号可换成稳定 ID。也可以直接输入序号打开操作菜单。多个号用空格分隔。"""


def _display(text: object) -> str:
    # A quoted input or a model question should never control the terminal.
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", str(text))


def _args(text: str, count: int) -> list[str]:
    values = text.split(maxsplit=count - 1) if text else []
    if len(values) < count:
        raise ValueError("缺少参数，请输入 /help 查看用法。")
    return values


class Shell:
    def __init__(self, engine: Engine, profile: Profile, root: Path):
        self.engine = engine
        self.profile = profile
        self.root = root
        self.numbers: dict[str, str] = {}
        self.rows: dict[str, str] = {}

    def _number(self, key: str) -> str:
        if key not in self.numbers:
            number = str(len(self.numbers) + 1)
            self.numbers[key] = number
            self.rows[number] = key
        return self.numbers[key]

    def _id(self, token: str) -> str:
        if token.isdecimal():
            if token not in self.rows:
                raise ValueError("没有这个序号。数字原话请用 /say 输入。")
            return self.rows[token]
        return token

    def _items(self):
        p = self.profile
        return {x.id: x for x in [*p.businesses, *p.facts, *p.questions]}

    def show(self, previous: dict | None = None) -> None:
        p = self.profile
        title = _display(p.brand.name or "未命名品牌")
        print(f"\n{title}（品牌名{'可公开' if p.brand.public else '仅内部'}） · 会话 {p.id}")
        sections = {"confirmed": [], "pending": [], "disputed": []}
        scopes = {b.id: b.name for b in p.businesses}
        scopes["brand"] = "品牌通用"
        for key, item in self._items().items():
            if item.status not in sections:
                continue
            mark = "＋ " if previous is not None and previous.get(key) != item else ""
            line = f"{mark}[{self._number(key)}] {key}  "
            if key in scopes:
                line += f"业务 · {item.name}"
                if item.aliases:
                    line += "（别名 " + "、".join(item.aliases) + "）"
            else:
                scope = scopes.get(item.scope, "归属待定")
                line += f"{scope} · {item.label}  {item.value}"
                if item.qualifiers:
                    line += "  " + "，".join(f"{k}={v}" for k, v in item.qualifiers.items())
                permission = ("暂停公开，请重新设置许可" if item.id in p.hold_ids
                              else VISIBILITY[item.visibility])
                line += f"  [{KINDS[item.kind]} / {permission} / v{item.revision}]"
                if item.replaces:
                    line += f"  修订 {item.replaces}"
                if item.issue:
                    detail = re.sub(r"(?<![A-Za-z0-9])S\d+\s*中\s*", "", item.issue)
                    if item.scope is None and p.clarifications:
                        detail = "归属待核对"
                    line += f"  待核对 · {detail}"
                elif item.individual and item.status == "pending":
                    line += "  需单独确认"
            line = _display(line)
            if item.status == "pending":
                source = _display(item.evidence[-1].quote)
                if len(source) > 100:
                    source = source[:100] + f"…（/why {self._number(key)} 查看完整依据）"
                line += f"\n    原话「{source}」"
            sections[item.status].append(line)
        for status, heading in (
            ("confirmed", "已确认档案"), ("pending", "待确认候选"), ("disputed", "有争议，暂停公开")
        ):
            if sections[status] or status != "disputed":
                print("【" + heading + "】")
                print(*(sections[status] or ["暂无"]), sep="\n")
        if previous is not None:
            print("＋ 表示本轮新增或变动")
        for msg in p.notices:
            print(_display(msg))
        if not p.stopped:
            for msg in p.clarifications[:1]:
                print("【需要澄清】", _display(msg))
            for msg in p.suggestions[:3]:
                print("【可补充方向】", _display(msg))
        for record in p.inputs:
            if record.status in ("failed", "processing"):
                print(f"原文 {record.id} 整理失败或中断，可用 /retry {record.id} 重试。")

    def _menu(self, token: str) -> str:
        key = self._id(token)
        item = self._items().get(key)
        if item is None or item.status not in ("pending", "confirmed", "disputed"):
            raise ValueError("该条目已失效，请用 /show 查看当前档案。")
        options = []
        if item.status == "pending":
            options.extend([("确认属实", "confirm", ""), ("拒绝", "reject", "")])
        elif item.status == "disputed":
            options.append(("重新确认原说法（先处理修订候选）", "confirm", ""))
        if hasattr(item, "scope"):
            options.extend([("改内容", "edit", "新内容"), ("改归属", "move", "业务号或 brand")])
            if item.status == "confirmed":
                options.extend([("允许公开及相关业务名", "public", ""), ("仅内部", "private", "")])
        else:
            options.extend([("改名", "rename", "新名称"), ("补充原话", "for", "原话")])
        options.append(("查看依据", "why", ""))
        print("  ".join(f"{i} {o[0]}" for i, o in enumerate(options, 1)))
        choice = input("选择操作，回车取消 > ").strip()
        if not choice:
            return "/show"
        if choice not in {str(i) for i in range(1, len(options) + 1)}:
            raise ValueError("没有这个操作。")
        _, command, prompt = options[int(choice) - 1]
        extra = input(prompt + " > ").strip() if prompt else ""
        return f"/{command} {key} {extra}".strip()

    def _export(self, args: str) -> None:
        purpose = "internal" if args == "internal" else "public"
        scope = None
        if args not in {"", "brand", "internal"}:
            scope = "*" if args == "*" else [self._id(n) for n in args.split()]
        data = self.engine.export_profile(self.profile.id, scope=scope, purpose=purpose)
        content = json.dumps(data, ensure_ascii=False, indent=2)
        directory = self.root / "exports"
        path = directory / f"{purpose}-{uuid4().hex}.json"
        atomic_json(path, data)
        if purpose == "internal":
            print("【仅内部】含原始输入和历史，请勿直接用于公开内容。")
        print(content)
        print("已写入", path)

    def run_line(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        if line.isdecimal():
            line = self._menu(line)
        if not line.startswith("/"):
            line = "/say " + line
        command, *tail = line.split(maxsplit=1)
        args = tail[0] if tail else ""
        p, e = self.profile, self.engine
        sid = p.id
        if command in {"/help", "/show", "/history", "/skip", "/quit", "/brand-public", "/brand-private"} and args:
            raise ValueError("该命令不带参数。")
        if command == "/help":
            print(HELP)
            return
        if command == "/show":
            self.profile = e.get_profile(sid)
            self.show()
            return
        if command == "/export":
            self._export(args)
            return
        if command == "/history":
            print("【内部原文与历史】")
            print(json.dumps(p.model_dump(mode="json", include={"inputs", "history"}), ensure_ascii=False, indent=2))
            return
        if command == "/why":
            row = self._items().get(self._id(args))
            if row is None:
                raise ValueError("未找到这个条目。")
            print(row.model_dump_json(indent=2))
            return

        previous = self._items()
        if command == "/quit":
            self.profile = e.stop(sid)
            return
        if command == "/skip":
            updated = e.skip(sid)
        elif command == "/retry":
            updated = e.retry(sid, _args(args, 1)[0])
        elif command == "/say":
            updated = e.ingest(sid, _args(args, 1)[0])
        elif command == "/for":
            scope, text = _args(args, 2)
            updated = e.ingest(sid, text, business_id=self._id(scope))
        elif command == "/brand":
            updated = e.set_brand(sid, _args(args, 1)[0])
        elif command in {"/brand-public", "/brand-private"}:
            if not p.brand.name:
                raise ValueError("请先用 /brand 设置品牌名。")
            updated = e.set_brand(sid, p.brand.name, public=command == "/brand-public", expected=p)
        elif command == "/business":
            updated = e.add_business(sid, _args(args, 1)[0])
        elif command == "/rename":
            key, name = _args(args, 2)
            updated = e.rename_business(sid, self._id(key), name)
        elif command == "/add":
            scope, label, value = _args(args, 3)
            updated = e.add_fact(sid, self._id(scope), label, value)
        elif command in {"/edit", "/label", "/move", "/kind", "/qual"}:
            key, value = _args(args, 2)
            field = {"/edit": "value", "/label": "label", "/move": "scope",
                     "/kind": "kind", "/qual": "qualifiers"}[command]
            if field == "scope":
                value = self._id(value)
            elif field == "kind":
                value = {v: k for k, v in KINDS.items()}.get(value, value)
                if value not in KINDS:
                    raise ValueError("未知类型，请用 /help 查看支持的类型。")
            elif field == "qualifiers":
                value = json.loads(value)
                if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
                    raise ValueError("限定条件须为 JSON 对象，键和值均为字符串。")
            updated = e.edit_fact(sid, self._id(key), **{field: value})
        elif command in {"/confirm", "/reject", "/public", "/private", "/unknown", "/delete"}:
            keys = args.split()
            if not keys or ("all" in keys and (command != "/confirm" or len(keys) != 1)):
                raise ValueError("请指定条目，只有 /confirm 可单独使用 all。")
            updated = e.review(sid, [{"action": command[1:], "id": self._id(k)} for k in keys], expected=p)
        else:
            raise ValueError("未知命令，请输入 /help。以 / 开头的原话请加 /say。")
        self.profile = updated
        self.show(previous)

    def run(self) -> None:
        print("写一句真实业务情况，或输入序号操作。自然语言会提交给配置的模型。")
        print("手动录入可用 /business 和 /add。/help 查看帮助，/quit 保存退出。")
        self.show()
        while not self.profile.stopped:
            try:
                self.run_line(input("资料 > "))
            except (EOFError, KeyboardInterrupt):
                self.profile = self.engine.stop(self.profile.id)
            except (ValueError, OSError) as exc:
                print("操作未完成 ·", _display(exc))
                self.profile = self.engine.get_profile(self.profile.id)
                self.show()
        print(f"会话已保存。恢复请用 --session {self.profile.id}，保持相同的数据目录。")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="品牌资料采集与整理")
    parser.add_argument("--data-dir", type=Path, default=Path("data"), help="本地数据目录")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--session", help="恢复指定会话")
    mode.add_argument("--brand", help="新会话的内部品牌名，可稍后提供")
    mode.add_argument("--list", action="store_true", help="列出会话 ID")
    args = parser.parse_args(argv)
    try:
        engine = Engine(root=args.data_dir)
        if args.list:
            print(*(engine.list_sessions() or ["暂无会话"]), sep="\n")
        else:
            profile = engine.resume(args.session) if args.session else engine.create_session(args.brand)
            Shell(engine, profile, args.data_dir).run()
    except (ValueError, OSError) as exc:
        print("无法继续 ·", _display(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
