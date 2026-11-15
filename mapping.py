from __future__ import annotations

import json
from pathlib import Path

# Waarden die altijd aan de gebruiker gevraagd moeten worden en nooit
# opgeslagen mogen worden.
NEVER_STORE = {"iso 639-1", "639-1"}


class LanguageMapping:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(exist_ok=True)
        self._mapping: dict[str, str] = self._load()

    def _load(self) -> dict[str, str]:
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            # Migreer bestaande keys naar lowercase
            return {
                k.lower(): v for k, v in data.items() if k.lower() not in NEVER_STORE
            }
        return {}

    def get(self, key: str) -> str | None:
        if key.strip().lower() in NEVER_STORE:
            return None
        return self._mapping.get(key.lower())

    def add(self, key: str, value: str) -> None:
        if (len(key)) <= 1 or key.strip().lower() in NEVER_STORE:
            return
        self._mapping[key.lower()] = value
        self.path.write_text(
            json.dumps(self._mapping, ensure_ascii=False, indent=2), encoding="utf-8"
        )
