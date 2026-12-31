import re
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from scripts.check_index import problems


ROOT = Path(__file__).resolve().parents[1]


class DocumentationTests(unittest.TestCase):
    def test_local_links_and_heading_fragments(self):
        files = [*ROOT.glob("README*.md"), ROOT / "NOTICE.md", ROOT / "examples/README.md",
                 *(ROOT / "docs").glob("*.md")]
        for page in files:
            for link in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
                if link.startswith(("http://", "https://")):
                    continue
                with self.subTest(page=page.name, link=link):
                    name, _, anchor = unquote(link).partition("#")
                    dest = (page.parent / name).resolve() if name else page
                    self.assertIn(ROOT, dest.parents)
                    self.assertTrue(dest.exists(), link)
                    if anchor:
                        headings = [
                            line.lstrip("# ").strip().lower().replace(" ", "-")
                            for line in dest.read_text(encoding="utf-8").splitlines() if line.startswith("#")
                        ]
                        self.assertIn(anchor, headings)


@unittest.skipUnless(shutil.which("git"), "Git required")
class PublicationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "--quiet")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, stdout=subprocess.DEVNULL)

    def stage(self, name, data):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(data, encoding="utf-8")
        self.git("add", "-f", "--", name)
        return path

    def test_uses_staged_ini_and_never_prints_the_value(self):
        ini = self.stage("Config/DefaultEngine.ini", " SecurityToken = unit-test-placeholder\n")
        ini.write_text("", encoding="utf-8")
        issue, = problems(self.root)
        self.assertIn("DefaultEngine.ini", issue)
        self.assertNotIn("unit-test-placeholder", issue)
        self.git("add", "--", "Config/DefaultEngine.ini")
        self.assertEqual(list(problems(self.root)), [])

    def test_private_files_and_plugin_are_checked_without_blocking_the_demo(self):
        self.stage(".preview/HandRelay.html", "")
        self.stage("records/trial/events.csv", "")
        self.stage("log/sim/run-2.zip", "")
        self.stage("raw.mcap", "")
        self.stage("HandRelayReplay.uproject", '{"Plugins": []}')
        self.stage("docs/assets/occlusion1.mp4", "")
        self.assertEqual(len(list(problems(self.root))), 5)
        self.stage("HandRelayReplay.uproject", '{"Plugins":[{"Name":"AndroidFileServer","Enabled":false}]}')
        self.assertEqual(len(list(problems(self.root))), 4)
