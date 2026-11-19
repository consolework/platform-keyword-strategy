"""수강생용 스킬 ZIP: 소스 + SKILL.md + setup.md + .env.example + README.md 만 담는다.

.env · data/ · out/ · tests/ · __pycache__ 는 담지 않는다.
담는 모든 파일에 키 값 검사를 돌리고, 하나라도 걸리면 ZIP을 만들지 않는다.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

from .config import ROOT, Config
from .report import assert_no_secrets

TOP = "kw-strategy"


def zip_entries(root: Path = ROOT) -> list[tuple[str, Path]]:
    """(ZIP 안 이름, 원본 경로) 목록."""
    entries = [(f"{TOP}/kwstrategy/{p.name}", p) for p in sorted((root / "kwstrategy").glob("*.py"))]
    entries += [
        (f"{TOP}/SKILL.md", root / "skill" / "SKILL.md"),
        (f"{TOP}/setup.md", root / "skill" / "setup.md"),
        (f"{TOP}/.env.example", root / ".env.example"),
        (f"{TOP}/README.md", root / "README.md"),
    ]
    return entries


def build_zip(out: Path, cfg: Config, root: Path = ROOT) -> Path:
    out = Path(out)
    files: list[tuple[str, str]] = []
    for name, src in zip_entries(root):
        if not src.is_file():
            raise FileNotFoundError(f"ZIP에 넣을 파일이 없어요: {src.relative_to(root)}")
        text = src.read_text(encoding="utf-8")
        try:
            assert_no_secrets(text, cfg.secrets())
        except RuntimeError:
            raise RuntimeError(f"{name}에 키 값이 섞였어요 — ZIP을 만들지 않아요") from None
        files.append((name, text))
    # 검사를 모두 통과한 뒤에만 파일을 만든다.
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".part")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for name, text in files:
                z.writestr(name, text)
        tmp.replace(out)
    finally:
        if tmp.exists():
            tmp.unlink()
    return out
