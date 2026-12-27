"""Run with python -m unittest discover -s tests."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "project.py"


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "渠道培训"
        self.cli("init")
        self.cli("add", "定位")
        self.cli("add", "月费")

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT),
                                 str(self.root), *args], capture_output=True,
                                encoding="utf-8")
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout

    def manifest(self, folder=""):
        return json.loads((self.root / folder / "工程清单.json").read_text(encoding="utf-8"))

    def test_order_preserves_page_identity(self):
        self.cli("add", "案例", "--at", "2")
        self.assertEqual([p["id"] for p in self.manifest()["pages"]],
                         ["P001", "P003", "P002"])
        self.cli("move", "P002", "1")
        self.assertEqual(self.manifest()["pages"][0]["title"], "月费")
        self.cli("init", ok=False)
        self.cli("move", "P002", "0", ok=False)
        self.cli("check")

    def test_draft_replacement_and_snapshot(self):
        for key in ("old", "new"):
            (self.root / key).write_text(key, encoding="utf-8")
            self.cli("asset", key, key)
        for page in ("P001", "P002"):
            self.cli("use", page, "old")
        # The CLI checks file identity only. PowerPoint rendering is a separate step.
        sample = "页面/P002/sample.pptx"
        (self.root / sample).write_bytes(b"fixture")
        self.cli("pin", "P002", sample)
        self.cli("use", "P002", "new", "--replace", "old")
        self.assertIn("P002", self.cli("refs", "old"))
        self.assertNotIn("P001", self.cli("refs", "new"))
        self.cli("snapshot", "r001")
        saved = self.manifest("整套/r001")
        self.assertEqual(saved["omitted"], ["P001"])
        self.assertEqual(list(saved["assets"]), ["old"])
        self.cli("snapshot", "r001", ok=False)
        self.cli("use", "P002", "old", "--replace", "new")
        self.assertEqual(self.manifest()["pages"][1]["assets"], ["old"])
        self.assertEqual(saved, self.manifest("整套/r001"))

    def test_missing_changed_and_outside(self):
        asset = self.root / "table.csv"
        asset.write_bytes(b"old")
        self.cli("asset", "D1", asset.name)
        self.cli("asset", "D1", asset.name, ok=False)
        self.cli("asset", "D2", "../outside.csv", ok=False)
        self.cli("use", "P001", "D3", ok=False)
        self.cli("check")
        asset.write_bytes(b"new")
        self.cli("check", ok=False)
        asset.unlink()
        self.cli("check", ok=False)
