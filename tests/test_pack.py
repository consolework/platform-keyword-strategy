"""수강생용 스킬 ZIP: 담는 파일 목록 · 키 값 검사. 네트워크 없음."""
import io
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kwstrategy import cli  # noqa: E402
from kwstrategy.config import Config  # noqa: E402
from kwstrategy.pack import build_zip  # noqa: E402


class PackTest(unittest.TestCase):
    def test_zip_contents_and_no_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = build_zip(Path(tmp) / "k.zip", Config(env={}))
            self.assertTrue(out.exists())
            with zipfile.ZipFile(out) as z:
                names = z.namelist()
            for need in (
                "kw-strategy/SKILL.md",
                "kw-strategy/setup.md",
                "kw-strategy/.env.example",
                "kw-strategy/README.md",
                "kw-strategy/kwstrategy/__init__.py",
                "kw-strategy/kwstrategy/__main__.py",
                "kw-strategy/kwstrategy/cli.py",
                "kw-strategy/kwstrategy/pack.py",
            ):
                self.assertIn(need, names)
            for n in names:
                self.assertTrue(n.startswith("kw-strategy/"), n)
                self.assertFalse(n.endswith(".env"), n)
                self.assertNotIn("data/", n)
                self.assertNotIn("out/", n)
                self.assertNotIn("tests/", n)
                self.assertNotIn("__pycache__", n)
                self.assertFalse(n.endswith(".pyc"), n)

    def test_zip_refuses_when_secret_found(self):
        line = next(x for x in (ROOT / "skill" / "SKILL.md").read_text(encoding="utf-8").splitlines() if len(x.strip()) >= 10)
        cfg = Config(env={"APIFY_TOKEN": line.strip()})
        self.assertIn(line.strip(), cfg.secrets())
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "k.zip"
            with self.assertRaises(RuntimeError):
                build_zip(target, cfg)
            self.assertFalse(target.exists())

    def test_skill_md_has_frontmatter_order_and_rules(self):
        text = (ROOT / "skill" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nname: kw-strategy\n"))
        self.assertIn("description:", text.split("---")[1])
        for s in ("python -m kwstrategy", "--ai", "--only free,threads", "한줄 결론", "근거 URL", "조회 시각", "검색량 아님", "추론"):
            self.assertIn(s, text)

    def test_cli_pack_writes_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "d" / "k.zip"
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                code = cli.run(["pack", "--out", str(target)], cfg=Config(env={}))
            self.assertEqual(code, 0)
            self.assertTrue(target.exists())
            self.assertIn("k.zip", err.getvalue())


if __name__ == "__main__":
    unittest.main()
