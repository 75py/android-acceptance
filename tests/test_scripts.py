"""Tests of the parts that need no emulator. Run: python3 -m unittest discover tests   (needs Pillow and git)"""
import contextlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import breaks  # noqa: E402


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
        xml.write_text(xml.read_text().replace('name="saves" time="1">', 'name="saves" time="1"><failure>lost</failure>'))
        self.assertIn("lost", self.report(False))

    def test_tells_what_was_tried_again(self):
        self.run_tests("opens", "saves", "showsAds", "hasNoAds")
        self.assertNotIn("やり直した", self.report(True))
        (self.module / "build/outputs/saves-retries.txt").write_text("typed 20 again\n")
        page = self.report(True)
        self.assertIn("やり直した", page)
        self.assertIn("- saves: typed 20 again", page)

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


LINE = "=" * 40


def entry(process, reason, tag="data_app_crash", package=None, subject=""):
    head = f"Process: {process}\nFlags: 0x3\nPackage: {package or process} v1 (1.0)\nForeground: Yes\n{subject}"
    return tag, f"{LINE}\n2027-01-02 10:00:00 {tag} (text, 99 bytes)\n{head}\n{reason}\n\tat a.b\n\n"


def crashes_of(*entries, events="", app="com.example.acceptance"):
    """What look-for-crashes.sh writes."""
    text = f"App under test: {app}\nIts other processes: org.example.named org.example.second \n"
    for kind in ("crash", "native_crash", "anr"):
        for tag in (f"data_app_{kind}", f"system_app_{kind}"):
            text += f"Record: {tag}\nDrop box contents: 9 entries\n" + ("".join(e for t, e in entries if t == tag) or "(No entries found.)\n")
    return text + f"Events:\n--------- beginning of events\n{events}Everything was read.\n"


class Crashes(Case):
    def page(self, passes, text):
        self.run_tests("opens", "saves", "showsAds", "hasNoAds")
        file = self.dir / "crashes.txt"
        if text is not None:
            file.write_text(text)
        return self.report(passes, ACCEPTANCE_CRASHES=str(file))

    def test_passes_when_nothing_crashed(self):
        self.assertNotIn("異常終了", self.page(True, crashes_of()))

    def test_fails_for_each_way_in_which_the_app_goes_wrong(self):
        app = "com.example.acceptance"
        for crash, expected in (
            (entry(app, "java.lang.Error: x"), f"{app} crashed at 2027-01-02 10:00:00: java.lang.Error: x"),
            (entry(app, "java.lang.Error: x\n\tat a.b\nCaused by: java.lang.Error: y\nCaused by: z"), f"{app} crashed at 2027-01-02 10:00:00: z"),
            (entry(f"{app}:other", "java.lang.Error: x", package=app), f"{app}:other crashed"),
            (entry("org.example.named", "java.lang.Error: x", package=app), "org.example.named crashed"),
            (entry(app, "*** ***\npid: 1\nsignal 11 (SIGSEGV)", "data_app_native_crash"), f"{app} crashed in native code at 2027-01-02 10:00:00: signal 11 (SIGSEGV)"),
            (entry(app, "CPU usage", "data_app_anr", subject="Subject: Input dispatching timed out\n"), f"{app} stopped answering at 2027-01-02 10:00:00: Input dispatching"),
            (entry(app, "java.lang.Error: x", "system_app_crash"), f"{app} crashed"),
        ):
            with self.subTest(expected):
                page = self.page(False, crashes_of(entry("com.other", "java.lang.Error: y"), crash))
                self.assertIn(f"whatever the tests say. {expected}", page)
                self.assertEqual(page.count("whatever the tests say"), 1)

    def test_only_writes_down_what_other_apps_do(self):
        # The names start the same, but these are other apps.
        others = entry("com.example.acceptance2", "java.lang.Error: x"), entry("com.example", "CPU usage", "data_app_anr")
        page = self.page(True, crashes_of(*others))
        self.assertIn("- `com.example.acceptance2 crashed", page)
        self.assertIn("- `com.example stopped answering", page)

    def test_lets_a_test_crash_the_app_on_purpose(self):
        on_purpose = "android.app.RemoteServiceException$CrashedByAdbException: shell-induced crash"
        event = "01-02 10:00:00.000  500  600 I am_crash: [7,0,com.example.acceptance,1,android.app.X,shell-induced crash,A.java,1]\n"
        self.page(True, crashes_of(entry("com.example.acceptance", on_purpose), events=event))
        self.page(True, crashes_of(events=event))
        self.page(False, crashes_of(entry("com.example.acceptance", on_purpose), entry("com.example.acceptance", "java.lang.Error: x")))
        # Only the one on purpose is recorded yet.
        later = event.replace("shell-induced crash", "x")
        self.page(False, crashes_of(entry("com.example.acceptance", on_purpose), events=event + later))

    def test_counts_a_crash_once(self):
        event = "01-02 10:00:00.000  500  600 I am_crash: [7,0,com.example.acceptance,1,java.lang.Error,x,A.java,1]\n"
        recorded = entry("com.example.acceptance", "java.lang.Error: x")
        for text, count in ((crashes_of(recorded, events=event), 1), (crashes_of(recorded, events=event * 2), 2)):
            self.assertEqual(self.page(False, text).count("whatever the tests say"), count)

    def test_sees_what_android_has_only_noted_as_an_event(self):
        for event in (
            "01-02 10:00:00.000  500  600 I am_anr  : [0,7,com.example.acceptance:other,1,Input dispatching timed out]\n",
            "I/am_crash(  500): [7,0,com.example.acceptance,1,java.lang.Error,x,A.java,1]\n",
            "I/am_crash(  500): [7,0,org.example.named,1,java.lang.Error,x,A.java,1]\n",
        ):
            self.assertIn("whatever the tests say", self.page(False, crashes_of(events=event)))

    def test_fails_when_nobody_looked(self):
        whole = crashes_of()
        for text in (None, "", whole.replace("Everything was read.\n", ""), whole.replace("Drop box contents: 9 entries", "", 1)):
            self.assertIn("Nobody knows whether the app under test crashed", self.page(False, text))


class Hang(Case):
    """With an adb that answers, or that hangs itself."""

    def run_until(self, seconds, command, adb='echo "TestRunner: started: $*"', **env):
        (self.dir / "bin").mkdir()
        fake = self.dir / "bin/adb"
        fake.write_text(f"#!/bin/sh\n{adb}\n")
        fake.chmod(0o755)
        path = f"{fake.parent}:{os.environ['PATH']}"
        until = int(time.time()) + seconds
        return self.sh(ROOT / "scripts/run-until.sh", until, self.dir / "hang", "bash", "-c", command, PATH=path, **env)

    def test_leaves_a_command_alone_that_ends_in_time(self):
        for code in (0, 3):
            with self.subTest(code):
                self.assertEqual(self.run_until(60, f"exit {code}").returncode, code)
                self.assertFalse((self.dir / "hang").exists())
                shutil.rmtree(self.dir / "bin")

    def test_stops_a_command_and_what_it_started(self):
        run = self.run_until(1, f"trap '' TERM; sleep 31 & echo $! > pid; timeout 30 sleep 32 & echo $! >> pid; wait; sleep 30")
        self.assertEqual(run.returncode, 124, run.stdout + run.stderr)
        self.assertIn("started: logcat", run.stdout)
        self.assertIn("started: logcat", (self.dir / "hang/log.txt").read_text())
        time.sleep(0.5)
        for pid in (self.dir / "pid").read_text().split():
            self.assertIn(self.sh("ps", "-o", "stat=", "-p", pid).stdout.strip(), ("", "Z"))

    @unittest.skipUnless(os.environ.get("GITHUB_ACTIONS"), "It would stop the Gradle daemons of this machine.")
    def test_stops_the_daemon_of_gradle(self):
        name = "/jdk/bin/java -cp gradle.jar org.gradle.launcher.daemon.bootstrap.GradleDaemon"
        daemon = subprocess.Popen(["bash", "-c", f"exec -a '{name}' sleep 40"], start_new_session=True)
        self.addCleanup(daemon.kill)
        self.assertEqual(self.run_until(1, "sleep 30", GITHUB_ACTIONS="true").returncode, 124)
        self.assertEqual(daemon.wait(5), -9)

    def test_goes_on_when_the_device_does_not_answer(self):
        run = self.run_until(0, "sleep 300", adb="echo offline; exit 1")
        self.assertEqual(run.returncode, 124, run.stdout + run.stderr)
        self.assertIn("Did not finish: adb logcat", (self.dir / "hang/log.txt").read_text())
        self.assertIn("no picture", (self.dir / "hang/screen.txt").read_text())

    def test_the_page_tells_it(self):
        self.run_tests("opens", "saves", "showsAds", "hasNoAds")
        hang = self.dir / "hang"
        self.assertNotIn("took too long", self.report(True, ACCEPTANCE_HANG=str(hang)))
        hang.mkdir()
        (hang / "screen.png").write_bytes(self.shot("opens").read_bytes())
        cut = self.module / "build/outputs/TEST-cut.xml"
        cut.write_text('<testsuite><testcase name="opens"')  # The tests were stopped while they wrote it.
        page = self.report(False, ACCEPTANCE_HANG=str(hang))
        cut.unlink()
        self.assertIn("took too long", page)
        self.assertIn("TEST-cut.xml cannot be read", page)
        self.assertIn("hang/screen.png", page)
        shutil.rmtree(hang)
        self.report(True, ACCEPTANCE_HANG=str(hang))  # Nothing is left of an earlier run.
        self.assertFalse((self.out / "hang").exists())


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


class PublishedVersion(Case):
    def version(self, *releases, fails=False):
        """Runs the script with a made-up gh, which only applies --jq to these releases."""
        (self.dir / "bin").mkdir(exist_ok=True)
        gh = self.dir / "bin/gh"
        gh.write_text('#!/bin/sh\n' + ("echo 'HTTP 502' >&2; exit 1" if fails else 'while [ "$1" != --jq ]; do shift; done; jq -r "$2" releases'))
        gh.chmod(0o755)
        keys = ("tag_name", "prerelease", "draft")
        (self.dir / "releases").write_text(json.dumps([dict(zip(keys, (*release, False, False))) for release in releases]))
        return self.sh(ROOT / "scripts/published-version.sh", "me/app", PATH=f"{self.dir / 'bin'}:{os.environ['PATH']}")

    def test_takes_the_newest_full_release_of_google_play(self):
        run = self.version(("foss-2.0",), ("1.11", True), ("1.12", False, True), ("1.9",), ("1.10",), ("1.10-beta",), ("v3",))
        self.assertEqual((run.returncode, run.stdout), (0, "1.10\n"), run.stderr)

    def test_fails_when_the_version_is_unknown(self):
        for run in (self.version(), self.version(("1.0", True), ("foss-1.0",)), self.version(("1.0",), fails=True)):
            self.assertNotEqual(run.returncode, 0)
            self.assertEqual(run.stdout, "")


class PrepareLibraries(Case):
    def test_looks_in_the_copy_first_and_tries_longer(self):
        for _ in range(2):  # A job can do this twice.
            self.assertEqual(self.sh(ROOT / "scripts/prepare-libraries.sh", GRADLE_USER_HOME=str(self.dir / "gradle")).returncode, 0)
        properties = (self.dir / "gradle/gradle.properties").read_text()
        self.assertEqual(properties.count("systemProp.org.gradle.internal.repository.max.tentatives=7\n"), 1)
        script = (self.dir / "gradle/init.d/maven-central-copy.gradle").read_text()
        self.assertIn("maven-central.storage-download.googleapis.com", script)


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


TESTS = """
class AcceptanceTest {
    @Before
    fun setUp() = clear()

    /** Opens it. */
    @Test
    fun opens() {
        find("title", LONG)
    }

    @Test
    fun saves() {
        tap("save")
        val title = "x"
    }

    private fun tap(text: String) = find(text, 1)

    private fun find(text: String, seconds: Int) = Unit

    private fun clear() = Unit

    private companion object {
        const val LONG = 20
    }
}
"""
BREAKS = {
    "dead": {"id": "dead", "what": "x", "expect": ["opens", "saves"], "edits": [["a", "b", "c"]]},
    "lost": {"id": "lost", "what": "x", "expect": ["saves"], "edits": [["a", "b", "d"]]},
}


class Breaks(Case):
    def needed(self, *change, new=BREAKS):
        code = breaks.declarations({"A.kt": TESTS})
        changed = TESTS.replace(*change) if change else TESTS
        self.assertTrue(not change or changed != TESTS)
        return breaks.needed(BREAKS, new, code, breaks.declarations({"A.kt": changed}))

    def test_nothing_is_needed_when_only_words_change(self):
        self.assertEqual(self.needed(), [])
        self.assertEqual(self.needed("/** Opens it. */", "// Opens: it \"all\""), [])
        self.assertEqual(self.needed(new=BREAKS | {"lost": BREAKS["lost"] | {"what": "y"}}), [])

    def test_a_changed_test_needs_a_break(self):
        self.assertEqual(self.needed('tap("save")', 'repeat(3) { tap("save") }'), ["lost"])
        self.assertEqual(self.needed('"title"', '"other"'), ["dead"])

    def test_what_a_test_uses_counts(self):
        self.assertEqual(self.needed("LONG = 20", "LONG = 60"), ["dead"])
        self.assertEqual(self.needed("find(text, 1)", "find(text, 2)"), ["lost"])
        self.assertEqual(self.needed("seconds: Int) = Unit", "seconds: Int) = retry()"), ["dead"])  # For both tests.
        self.assertEqual(self.needed("clear() = Unit", "clear() = reset()"), ["dead"])

    def test_setup_that_is_gone_needs_a_break_for_each_test(self):
        self.assertEqual(self.needed("    @Before\n", ""), ["dead"])  # For both tests.
        self.assertEqual(self.needed("    @Before\n    fun setUp() = clear()\n", ""), ["dead"])

    def test_the_class_of_a_test_counts(self):
        self.assertEqual(self.needed("class AcceptanceTest {", "class AcceptanceTest : Lenient() {"), ["dead"])  # For both tests.
        init = lambda text: breaks.declarations({"A.kt": TESTS.replace("    private companion", "    init {\n        " + text + "\n    }\n\n    private companion")})
        self.assertEqual(breaks.affected(init("strict()"), init("lenient()")), {"opens", "saves"})

    def test_what_a_class_starts_with_counts_for_each_test(self):
        code = lambda text: breaks.declarations({"A.kt": TESTS.replace("    private companion", f"    private val start =\n        launch({text})\n\n    private companion")})
        self.assertEqual(breaks.affected(code("strict()"), code("lenient()")), {"opens", "saves"})

    def test_what_follows_a_function_in_a_test_counts(self):
        code = lambda text: breaks.declarations({"A.kt": TESTS.replace('        val title = "x"', f'        fun headline() = "x"\n        fun other() = 1\n        check(headline(), "{text}")')})
        self.assertEqual(breaks.affected(code("x"), code("y")), {"saves"})

    def test_an_import_from_elsewhere_counts(self):
        imports = lambda package: breaks.declarations({"A.kt": f"package x\n\nimport {package}.Color\nimport b.find as look\n" + TESTS.replace('"x"', "Color.RED")})
        self.assertEqual(breaks.affected(imports("a"), imports("b")), {"saves"})
        self.assertEqual(breaks.affected(imports("a"), imports("a")), set())
        both = lambda a, b: breaks.declarations({f"{x}.kt": f"import {y}.look\n@Test\nfun {x}() = look()\n" for x, y in (("one", a), ("two", b))})
        self.assertEqual(breaks.affected(both("a", "b"), both("b", "a")), {"one", "two"})
        everything = breaks.declarations({"A.kt": "import a.*\n" + TESTS})
        self.assertEqual(breaks.affected(breaks.declarations({"A.kt": TESTS}), everything), {"opens", "saves"})

    def test_spaces_count_in_texts_only(self):
        self.assertEqual(self.needed('"title", LONG', '"title",   LONG'), [])
        self.assertEqual(self.needed('"title"', '"ti  tle"'), ["dead"])
        code = lambda text: breaks.declarations({"A.kt": TESTS.replace('"title"', text)})
        self.assertEqual(breaks.affected(code('"a b"'), code('"a  b"')), {"opens"})
        self.assertEqual(breaks.affected(code('"""a\n\nb"""'), code('"""a\nb"""')), {"opens"})

    def test_a_new_or_changed_break_is_needed(self):
        self.assertEqual(self.needed(new=BREAKS | {"new": BREAKS["dead"] | {"id": "new"}}), ["new"])
        self.assertEqual(self.needed(new=BREAKS | {"lost": BREAKS["lost"] | {"expect": []}}), ["lost"])

    def test_urls_are_no_comments(self):
        self.assertIn("//a.b", breaks.declarations({"A.kt": 'fun a() = open("https://a.b") // Go'})["a"])

    def module_with(self, old):
        for flavor in ("foss", "play"):
            shutil.rmtree(self.module / "src" / flavor)
        (self.module / "src/main/Both.kt").write_text("@Test\nfun saves() {}\n")
        (self.module / "breaks.json").write_text(json.dumps([
            {"id": "silent", "what": "鳴らない", "expect": ["saves"], "edits": [["AndroidManifest.xml", old, "android.permission.NFC"]]}
        ]))

    def breaks(self, *args):
        return self.sh("python3", ROOT / "scripts/breaks.py", *args, cwd=self.dir / "app")

    def test_breaks_the_app_and_finds_stale_breaks(self):
        self.module_with("android.permission.VIBRATE")
        self.assertEqual(self.breaks("verify").returncode, 0)
        self.assertEqual(self.breaks("list", "all").stdout, 'acceptance=["silent"]\n')
        self.assertNotEqual(self.breaks("list", "typo").returncode, 0)
        self.assertEqual(self.breaks("apply", "acceptance", "silent").returncode, 0)
        self.assertIn("permission.NFC", (self.dir / "app/AndroidManifest.xml").read_text())
        run = self.breaks("verify")
        self.assertIn("is 0 times", run.stdout)
        self.assertNotEqual(run.returncode, 0)

    def test_verify_finds_a_test_that_does_not_exist(self):
        self.module_with("android.permission.VIBRATE")
        (self.module / "src/main/Both.kt").write_text("@Test\nfun opens() {}\n")
        self.assertIn("there is no test saves", self.breaks("verify").stdout)

    def test_verify_finds_a_test_without_a_break(self):
        self.module_with("android.permission.VIBRATE")
        (self.module / "src/main/Both.kt").write_text("@Test\nfun opens() {}\n@Test\nfun saves() {}\n")
        run = self.breaks("verify")
        self.assertIn("no break in breaks.json is for the test opens", run.stdout)
        self.assertNotEqual(run.returncode, 0)

    def test_check_passes_only_when_the_test_failed(self):
        self.module_with("android.permission.VIBRATE")
        page = self.dir / "README.md"
        for text, passes in (("### ❌ saves\n\n```\nlost\n```\n### ✅ opens\n", True), ("### ✅ saves\n### ❌ opens\n", False), ("", False)):
            page.write_text(text)
            run = self.breaks("check", "acceptance", "silent", page)
            self.assertEqual(run.returncode == 0, passes, run.stdout)
            self.assertIn("鳴らない", self.sh("sh", "-c", f'echo "$1" | python3 {ROOT}/scripts/breaks.py table', "-", run.stdout).stdout)

    def test_check_fails_when_the_tests_hung(self):
        self.module_with("android.permission.VIBRATE")
        page = self.dir / "README.md"
        page.write_text("### ❌ saves\n")
        (self.dir / "hang").mkdir()
        run = self.breaks("check", "acceptance", "silent", page)
        self.assertIn("took too long", run.stderr)
        table = self.sh("sh", "-c", f'echo "$1" | python3 {ROOT}/scripts/breaks.py table', "-", run.stdout).stdout
        self.assertIn("時間切れで止めた", table)
        self.assertNotEqual(run.returncode, 0)

    def pull_request(self, *runs, change='tap("save")'):
        """Each run is (the tests of its commit, how its job ended)."""
        listed = json.dumps([*BREAKS.values()])
        contents = {"main": TESTS, "head": TESTS.replace(change, "other()")} | {f"run{i}": r[0] for i, r in enumerate(runs)}
        files = lambda commit: {"acceptance/breaks.json": listed, "acceptance/src/A.kt": contents[commit], "app/A.kt": commit}

        def gh(path):
            if path.startswith("compare/"):
                return {"merge_base_commit": {"sha": "main"}}
            if path.startswith("actions/workflows/"):
                return {"workflow_runs": [{"id": i, "head_sha": f"run{i}"} for i in range(len(runs))]}
            end = runs[int(path.split("/")[2])][1]
            return {"jobs": [{"name": "acceptance/lost", "conclusion": end, "html_url": "https://job"}]}

        event = self.dir / "event.json"
        event.write_text(json.dumps({"pull_request": {"base": {"sha": "main"}, "head": {"sha": "head", "ref": "fix"}}}))
        said = io.StringIO()
        with mock.patch.multiple(breaks, gh=gh, files_at=files, text_of=lambda text: text), contextlib.redirect_stdout(said):
            with mock.patch.dict(os.environ, {"GITHUB_EVENT_PATH": str(event)}):
                try:
                    breaks.pull_request()
                except SystemExit as e:
                    return e.code, said.getvalue()
        return 0, said.getvalue()

    def test_pull_request_needs_a_run_with_the_same_tests(self):
        same = TESTS.replace('tap("save")', "other()")
        self.assertEqual(self.pull_request()[0], 1)
        self.assertEqual(self.pull_request((TESTS, "success"))[0], 1)
        self.assertEqual(self.pull_request((same, "failure"))[0], 1)
        code, said = self.pull_request((same, "failure"), (same, "success"))
        self.assertEqual(code, 0)
        self.assertIn("https://job", said)


if __name__ == "__main__":
    unittest.main()
