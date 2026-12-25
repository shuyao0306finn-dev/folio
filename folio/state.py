"""每篇论文五段走到哪，全部记在 state.json。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .util import read_json, write_json

STAGES = ("download", "convert", "translate", "summarize", "archive")


def _now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")


class State:
    def __init__(self, path: Path, data: dict) -> None:
        self.path = path
        self.data = data

    @classmethod
    def load(cls, path: Path) -> "State":
        data = read_json(path, default=None) or {}
        data.setdefault("version", 1)
        data.setdefault("papers", {})
        return cls(path, data)

    def save(self) -> None:
        write_json(self.path, self.data)

    @property
    def papers(self) -> dict[str, dict]:
        return self.data["papers"]

    def upsert(self, slug: str, **fields) -> dict:
        paper = self.papers.setdefault(slug, {"stages": {}})
        paper.setdefault("stages", {})
        for key, value in fields.items():
            if value is not None:
                paper[key] = value
        return paper

    def mark(self, slug: str, stage: str, ok: bool = True, **info) -> None:
        paper = self.papers.setdefault(slug, {"stages": {}})
        entry = {"ok": ok, "at": _now()}
        entry.update({k: v for k, v in info.items() if v is not None})
        paper.setdefault("stages", {})[stage] = entry
        self.save()

    def stage(self, slug: str, stage: str) -> dict | None:
        return self.papers.get(slug, {}).get("stages", {}).get(stage)

    def done(self, slug: str, stage: str) -> bool:
        entry = self.stage(slug, stage)
        return bool(entry and entry.get("ok"))
