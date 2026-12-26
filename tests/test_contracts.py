import hashlib
import json
from pathlib import Path

from brand_intake import eval as runner
from brand_intake.engine import PROMPT
from brand_intake.schema_export import write_schemas
from brand_intake.schemas import Delta


def test_published_schema_matches_engine(tmp_path):
    write_schemas(tmp_path)
    for path in tmp_path.glob("*.json"):
        persisted = Path(__file__).resolve().parents[1] / "schemas" / path.name
        assert json.loads(path.read_text("utf-8")) == json.loads(persisted.read_text("utf-8"))
    assert json.loads(PROMPT.split("\nJSON Schema\n")[-1]) == Delta.model_json_schema()


def test_eval_protects_original_evidence(tmp_path, monkeypatch):
    from brand_intake.model_client import ModelClient, ModelReply
    monkeypatch.setattr(ModelClient, "from_env", classmethod(lambda cls: ModelClient(
        "https://example.invalid/v1", "offline", "offline")))
    seen = []

    def canned(self, system, user):
        seen.append(user)
        return ModelReply('{"next_action":"done"}')

    monkeypatch.setattr(ModelClient, "complete", canned)
    args = ["--live", "--cases", "A", "--data-dir", str(tmp_path / "state"),
            "--output", str(tmp_path / "run")]
    assert runner.main(args) == 0
    report = tmp_path / "run" / "A.json"
    before = report.read_bytes()
    calls = len(seen)
    summary = json.loads((tmp_path / "run" / "summary.json").read_text("utf-8"))
    assert hashlib.sha256((tmp_path / "run" / "prompt.txt").read_bytes()).hexdigest() == summary["prompt_sha256"]
    assert runner.main(args) == 2 and report.read_bytes() == before
    assert calls == len(seen)
