"""하루 저장본 · 하루 지출 장부 (파일). 유튜브 자료가 섞이므로 30일 넘은 저장본은 지운다."""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

KEEP_DAYS = 30


class Store:
    def __init__(self, root: Path):
        self.root = root
        (root / "cache").mkdir(parents=True, exist_ok=True)

    @staticmethod
    def cache_key(keyword: str, selected: set[str], counts: dict[str, int]) -> str:
        sig = json.dumps({"k": " ".join(keyword.split()).lower(), "s": sorted(selected), "c": {k: counts[k] for k in sorted(counts) if k in selected}}, ensure_ascii=False)
        return hashlib.sha1(sig.encode()).hexdigest()[:16]

    def _cache_path(self, day: date, key: str) -> Path:
        return self.root / "cache" / f"{day.isoformat()}_{key}.json"

    def load(self, day: date, key: str) -> dict[str, Any] | None:
        p = self._cache_path(day, key)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def save(self, day: date, key: str, report: dict[str, Any]) -> Path:
        p = self._cache_path(day, key)
        p.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        self.purge(day)
        return p

    def purge(self, today: date) -> int:
        cut = (today - timedelta(days=KEEP_DAYS)).isoformat()
        n = 0
        for p in (self.root / "cache").glob("*.json"):
            if p.name[:10] < cut:
                p.unlink()
                n += 1
        return n

    # ---- 지출 장부
    def _ledger(self) -> Path:
        return self.root / "ledger.json"

    def spent(self, day: date) -> float:
        p = self._ledger()
        if not p.exists():
            return 0.0
        return float(json.loads(p.read_text()).get(day.isoformat(), 0.0))

    # ---- AI 호출 수 (하루 상한)
    def ai_calls(self, day: date) -> int:
        p = self.root / "ai_calls.json"
        return int(json.loads(p.read_text()).get(day.isoformat(), 0)) if p.exists() else 0

    def add_ai_calls(self, day: date, n: int) -> int:
        p = self.root / "ai_calls.json"
        d = json.loads(p.read_text()) if p.exists() else {}
        d[day.isoformat()] = int(d.get(day.isoformat(), 0)) + n
        p.write_text(json.dumps(d, indent=1))
        return d[day.isoformat()]

    # ---- 유튜브 조회 수 (하루 상한)
    def youtube_calls(self, day: date) -> int:
        p = self.root / "youtube_calls.json"
        return int(json.loads(p.read_text()).get(day.isoformat(), 0)) if p.exists() else 0

    def add_youtube_call(self, day: date) -> int:
        p = self.root / "youtube_calls.json"
        d = json.loads(p.read_text()) if p.exists() else {}
        d[day.isoformat()] = int(d.get(day.isoformat(), 0)) + 1
        p.write_text(json.dumps(d, indent=1))
        return d[day.isoformat()]

    def add_spent(self, day: date, usd: float) -> float:
        p = self._ledger()
        d = json.loads(p.read_text()) if p.exists() else {}
        d[day.isoformat()] = round(float(d.get(day.isoformat(), 0.0)) + usd, 4)
        p.write_text(json.dumps(d, indent=1))
        return d[day.isoformat()]
