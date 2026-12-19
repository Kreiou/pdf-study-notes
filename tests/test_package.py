"""Check skill metadata and local reference portability."""
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "pdf-study-notes"


class PackageTest(unittest.TestCase):
    def test_skill_metadata(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        match = re.match(r"\A---\n(.*?)\n---", text, re.S)
        self.assertIsNotNone(match)
        meta = yaml.safe_load(match.group(1))
        self.assertEqual(meta["name"], SKILL.name)
        self.assertTrue(0 < len(meta["description"]) <= 1024)
        self.assertNotIn("[TODO:", text)

    def test_local_markdown_references_resolve(self):
        for file in ROOT.rglob("*.md"):
            if any(part.startswith(".test-") or part in ("work", ".git") for part in file.relative_to(ROOT).parts):
                continue
            for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", file.read_text(encoding="utf-8")):
                if "://" in target or target.startswith("#"):
                    continue
                self.assertTrue((file.parent / target.split("#")[0]).is_file(), f"{file}: {target}")

    def test_ui_metadata_and_invocation(self):
        ui = yaml.safe_load((SKILL / "agents" / "openai.yaml").read_text(encoding="utf-8"))
        self.assertIn("$pdf-study-notes", ui["interface"]["default_prompt"])
        self.assertTrue(25 <= len(ui["interface"]["short_description"]) <= 64)
        self.assertNotEqual(ui.get("policy", {}).get("allow_implicit_invocation"), False)

    def test_ci_workflow_exists(self):
        ci = ROOT / ".github" / "workflows" / "test.yml"
        tpl = ROOT / "tools" / "ci-workflow.yml"
        target = ci if ci.is_file() else tpl
        self.assertTrue(target.is_file(), "CI workflow or template file must exist")
        text = target.read_text(encoding="utf-8")
        self.assertIn("unittest discover", text)
        self.assertIn("tools/package.py", text)


if __name__ == "__main__":
    unittest.main()
