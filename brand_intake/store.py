"""Atomic per-session local storage. No global database or fallback to empty data."""
import json
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock, Timeout
from pydantic import ValidationError

from .schemas import Profile


def atomic_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
        ) as stream:
            tmp = Path(stream.name)
            json.dump(obj, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


class Store:
    def __init__(self, root: Path | str):
        self.root = Path(root) / "sessions"
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, sid: str) -> Path:
        if not isinstance(sid, str) or not re.fullmatch(r"s_[0-9a-f]{16}", sid):
            raise ValueError("无效会话 ID")
        return self.root / (sid + ".json")

    def list_sessions(self) -> list[str]:
        return sorted(p.stem for p in self.root.glob("s_*.json")
                      if re.fullmatch(r"s_[0-9a-f]{16}", p.stem))

    def read(self, sid: str) -> Profile:
        path = self.path(sid)
        try:
            profile = Profile.model_validate_json(path.read_bytes())
            required = {"id", "schema_version", "brand", "inputs", "businesses", "facts", "questions",
                        "history", "hold_ids"}
            if not required <= profile.model_fields_set:
                raise ValueError(f"档案不完整，已保留原文件 {path.name}")
            for item in [profile.brand, *profile.inputs, *profile.businesses, *profile.entries]:
                if "id" not in item.model_fields_set:
                    raise ValueError(f"档案缺少稳定 ID，已保留原文件 {path.name}")
            if profile.id != sid:
                raise ValueError("会话 ID 与文件不一致")
            return profile
        except FileNotFoundError:
            raise ValueError("找不到该会话") from None
        except ValidationError:
            raise ValueError(f"档案无效，已保留原文件。请检查或恢复备份 {path.name}") from None

    def save(self, profile: Profile):
        data = profile.model_dump(mode="json")
        Profile.model_validate(data)
        atomic_json(self.path(profile.id), data)

    def delete(self, sid: str):
        self.path(sid).unlink(missing_ok=True)

    @contextmanager
    def locked(self, sid: str):
        try:
            with FileLock(str(self.path(sid)) + ".lockfile", timeout=1):
                yield
        except Timeout:
            raise ValueError("会话正在更新，请稍后再试") from None
