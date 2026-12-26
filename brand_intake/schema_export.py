"""Create readable contracts from the exact same classes the engine validates."""
from pathlib import Path

from .schemas import Decision, Delta, Profile
from .rows import Observations
from .store import atomic_json


def write_schemas(directory: Path):
    for model in (Profile, Delta, Decision, Observations):
        atomic_json(directory / (model.__name__.lower() + ".schema.json"), model.model_json_schema())


if __name__ == "__main__":
    write_schemas(Path("schemas"))
