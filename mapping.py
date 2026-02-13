from __future__ import annotations

import json
from pathlib import Path


class LanguageMapping:
    def __init__(self, path: Path) -> None:
        self.path =  path
        self.path.parent.mkdir(exist_ok=True)
        self._mapping: dict[str, str] = self._load()

    def _load(self) -> dict[str, str]:
        if self.path.exists():
            return json.loads(self.path.read_text(encoding="utf-8"))
        return {}

    def get(self, key: str) -> str | None:
        return self._mapping.get(key)

    def add(self, key: str, value: str) -> None:
        self._mapping[key] = value
        self.path.write_text(
            json.dumps(self._mapping, ensure_ascii=False, indent=2), encoding="utf-8"
        )
