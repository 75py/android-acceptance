"""Tests of the parts that need no emulator. Run: python3 -m unittest discover tests   (needs Pillow and git)"""
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name)
        self.module = self.dir / "app/acceptance"
        shutil.copytree(ROOT / "tests/app", self.dir / "app", ignore=shutil.ignore_patterns("build"))
        self.out = self.dir / "results"

    def sh(self, *command, cwd=None, **env):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("ACCEPTANCE_", "ANDROID_API", "GITHUB_"))}
        return subprocess.run([*map(str, command)], cwd=cwd or self.dir, env=clean | env, capture_output=True, text=True)

    def run_tests(self, *names):
        run = self.sh(ROOT / "tests/fake-tests.sh", self.module, *names)
        self.assertEqual(run.returncode, 0, run.stderr)

    def shot(self, name):
        return self.module / f"build/outputs/{name}-01-screen.png"

    def report(self, passes, **env):
        run = self.sh("python3", ROOT / "scripts/acceptance-report.py", self.module, self.out, self.dir / "main", **env)
        self.assertEqual(run.returncode == 0, passes, run.stdout + run.stderr)
        return (self.out / env.get("ACCEPTANCE_FLAVOR", "") / "README.md").read_text(encoding="utf-8")


class Report(Case):
    def test_passes_when_every_test_ran(self):
        self.run_tests("opens", "saves", "showsAds", "hasNoAds")
        self.assertIn("4件の試験のうち4件が成功", self.report(True))

    def test_fails_when_nothing_ran(self):
        self.report(False)

    def test_fails_when_a_test_is_missing(self):
        self.run_tests("opens", "showsAds", "hasNoAds")
        self.assertIn("saves did not run and pass exactly once", self.report(False))

    def test_fails_when_a_test_failed(self):
        self.run_tests("opens", "saves", "showsAds", "hasNoAds")
        xml = self.module / "build/outputs/TEST-fake.xml"
        xml.write_text(xml.read_text().replace('name="saves" time="1"/>', 'name="saves" time="1"><failure>lost</failure></testcase>'))
        self.assertIn("lost", self.report(False))

    def test_fails_when_the_checklist_forgets_a_test(self):
        self.run_tests("opens", "saves", "showsAds", "hasNoAds")
        checklist = self.module / "CHECKLIST.md"
        checklist.write_text("\n".join(line for line in checklist.read_text().splitlines() if "saves" not in line))
        self.assertIn("CHECKLIST.md does not name saves", self.report(False))

    def test_fails_without_a_screenshot(self):
        self.run_tests("opens", "saves", "showsAds", "hasNoAds")
        self.shot("saves").unlink()
        self.assertIn("saves left no screenshot", self.report(False))

    def test_counts_tests_outside_of_gradle(self):
        (self.dir / "app/scripts").mkdir()
        (self.dir / "app/scripts/restart-test.py").write_text('NAME = "comesBack"\n')
        self.run_tests("opens", "saves", "showsAds", "hasNoAds")
        self.assertIn("comesBack did not run", self.report(False))

    def test_only_looks_at_the_tests_with_the_annotation(self):
        self.run_tests("saves")
        page = self.report(True, ACCEPTANCE_ONLY="OldestAndroid", ANDROID_API="26")
        self.assertIn("(Android API 26)", page)
        self.assertNotIn("一覧", page)

    def test_update_is_only_about_its_own_tests(self):
        (self.dir / "app/scripts").mkdir()
        (self.dir / "app/scripts/restart-test.py").write_text('NAME = "comesBack"\n')
        self.run_tests("opens", "saves", "showsAds", "hasNoAds")
        page = self.report(True, ACCEPTANCE_UPDATE_FROM="1.2.0")
        self.assertIn("# 更新の試験の結果(1.2.0から)", page)
        self.assertIn("試験用の鍵", page)
        self.assertIn("「こう動くべき」の一覧", page)
        self.assertNotIn("画面の変化", page)
        self.run_tests("opens", "showsAds", "hasNoAds")
        self.report(False, ACCEPTANCE_UPDATE_FROM="1.2.0")

    def test_leaves_out_the_other_variant(self):
        self.run_tests("opens", "saves", "hasNoAds")
        page = self.report(True, ACCEPTANCE_FLAVOR="foss", ACCEPTANCE_LABEL="F-Droid版")
        self.assertIn("# 受け入れ試験の結果: F-Droid版", page)
        self.assertNotIn("showsAds", page)
        self.report(False, ACCEPTANCE_FLAVOR="play")

    def test_shows_what_changed_but_not_specks(self):
        self.run_tests("opens", "saves", "showsAds", "hasNoAds")
        (self.dir / "main").mkdir()
        for name, points in (("opens", 50), ("saves", 4), ("showsAds", 0), ("hasNoAds", 0)):
            shutil.copy(self.shot(name), self.dir / "main")
            image = Image.open(self.shot(name))
            image.paste("black", (0, 0, points, 1)) if points else None
            image.save(self.shot(name))
        page = self.report(True)
        self.assertIn("4枚のうち3枚は変化なし", page)
        self.assertIn("| opens-01-screen | 0.50% |", page)


class Published(Case):
    def git(self, *command):
        run = self.sh("git", "-c", "user.name=test", "-c", "user.email=test", *command, cwd=self.dir / "origin")
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_builds_the_sources_of_the_tag(self):
        (self.dir / "origin").mkdir()
        self.git("init", "-q", "-b", "main")
        for version in ("old", "new"):
            (self.dir / "origin/version").write_text(version)
            self.git("add", "-A")
            self.git("commit", "-qm", version)
            if version == "old":
                self.git("tag", "1.0")
        self.sh("git", "clone", "-q", "--depth", "1", f"file://{self.dir}/origin", "copy")
        script = ROOT / "scripts/build-published.sh"
        output = self.dir / "temp/published.apk"
        output.parent.mkdir()
        run = self.sh(script, "1.0", "cp version app.apk", "app.apk", output, cwd=self.dir / "copy")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(output.read_text(), "old")
        self.assertEqual((self.dir / "copy/version").read_text(), "new")
        self.assertNotEqual(self.sh(script, "2.0", "true", "app.apk", output, cwd=self.dir / "copy").returncode, 0)


class Publish(Case):
    def publish(self, **env):
        self.sh("git", "init", "-q", "--bare", "remote")
        copy = self.dir / "copy"
        shutil.copytree(self.out, copy)
        run = self.sh(ROOT / "scripts/publish.sh", "acceptance-results", cwd=copy, REMOTE=str(self.dir / "remote"), DEFAULT_BRANCH="main", **env)
        self.assertEqual(run.returncode, 0, run.stderr)

    def files(self, branch):
        return self.sh("git", "--git-dir=remote", "ls-tree", "-r", "--name-only", branch).stdout.split()

    def test_keeps_logs_out_and_sets_the_baseline(self):
        self.run_tests("opens", "saves", "showsAds", "hasNoAds")
        self.report(True)
        (self.out / "log.txt").touch()
        (self.out / "before-old.png").touch()
        self.publish(RESULT="success", GITHUB_REF="refs/heads/main")
        self.assertIn("README.md", self.files("acceptance-results"))
        self.assertNotIn("log.txt", self.files("acceptance-results"))
        self.assertEqual(len(self.files("acceptance-baseline")), 4)

    def test_keeps_the_baseline_of_main(self):
        self.run_tests("opens", "saves", "showsAds", "hasNoAds")
        self.report(True)
        self.publish(RESULT="success", GITHUB_REF="refs/pull/1/merge")
        self.assertEqual(self.files("acceptance-baseline"), [])

    def test_keeps_the_baseline_when_a_test_failed(self):
        self.run_tests("opens")
        self.report(False)
        self.publish(RESULT="failure", GITHUB_REF="refs/heads/main")
        self.assertEqual(self.files("acceptance-baseline"), [])

    def test_leads_to_each_variant(self):
        for flavor, ads, label in (("play", "showsAds", "Play版"), ("foss", "hasNoAds", "F-Droid版")):
            self.run_tests("opens", "saves", ads)
            self.report(True, ACCEPTANCE_FLAVOR=flavor, ACCEPTANCE_LABEL=label)
        self.publish(RESULT="success", GITHUB_REF="refs/heads/main")
        page = self.sh("git", "--git-dir=remote", "show", "acceptance-results:README.md").stdout
        self.assertIn("## [Play版](play/README.md)\n\n✅ 合格", page)
        self.assertIn("## [F-Droid版](foss/README.md)", page)
        self.assertIn("foss/hasNoAds-01-screen.png", self.files("acceptance-baseline"))


if __name__ == "__main__":
    unittest.main()
