#!/usr/bin/env python3
"""Collects the acceptance test output into a folder that GitHub shows as a page.

Usage: acceptance-report.py <acceptance folder> <report folder> [<folder with the screenshots of main>]

Fails unless every test ran and passed, and acceptance/CHECKLIST.md names each of them. Gradle alone
is not enough: it reports success when the app could not even be installed.
Also fails when the app under test crashed or stopped answering, even if every test passed. Other apps only get a line.

The folder gets README.md and the screenshots. With the screenshots of main's last passing run, the
page also shows which screens changed. That is for people to look at and never fails the run.
The device logs and the screen contents of failed tests stay in the artifact of the run.

A test that does something again because it did not work the first time writes a line for each time into
<test>-retries.txt beside its screenshots. The page then says so, also when the test passed.

Environment variables, all optional:
ACCEPTANCE_ONLY    The annotation of the tests that ran, when these are not all.
ACCEPTANCE_FLAVOR  The variant that was tested. The tests of the others, in src/<flavor>, are left out, and the
                   page goes to <report folder>/<flavor>. Its old screenshots are in <folder of main>/<flavor>.
ACCEPTANCE_LABEL   What the page calls the variant.
ACCEPTANCE_UPDATE_FROM  The published version, when the tests update from it. The tests in scripts/ are then left out,
                   and no screenshots are compared.
ACCEPTANCE_CRASHES  What look-for-crashes.sh wrote. Without it, nobody looked whether the app crashed.
ANDROID_API        Shown in the title when only some tests ran.
"""
import collections
import fnmatch
import os
import pathlib
import re
import shutil
import sys
import xml.etree.ElementTree as ET

import crashes

flavor = os.environ.get("ACCEPTANCE_FLAVOR", "")
label = os.environ.get("ACCEPTANCE_LABEL") or flavor
only = os.environ.get("ACCEPTANCE_ONLY")
update_from = os.environ.get("ACCEPTANCE_UPDATE_FROM")
module, report = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]) / flavor
before = pathlib.Path(sys.argv[3]) / flavor if len(sys.argv) > 3 else None
SMALL = 0.003  # A change of less than this share of the screen is listed as a small one.
SHADE = 8  # Of 255. A person does not see so small a difference between two colors.
SPECKS = 4  # So few points can be drawn differently each time. A person does not see them.

outputs = module / "build" / "outputs"
TEST = r"@Test\s+fun (\w+)"
code = list((module / "src").rglob("*.kt"))
sources = [f for f in code if not flavor or f.relative_to(module / "src").parts[0] in ("main", flavor)]
others = {name for f in code if f not in sources for name in re.findall(TEST, f.read_text())}  # Only in other variants.
expected = collections.Counter(name for f in sources for name in re.findall(TEST, f.read_text()))
for script in [] if update_from else (module.parent / "scripts").glob("*-test.py"):
    expected.update(re.findall(r'^NAME = "(\w+)"', script.read_text(), re.M))
if only:
    expected = collections.Counter(name for f in sources for name in re.findall(rf"@{only}\s+{TEST}", f.read_text()))
ran, passed, problems = collections.Counter(), collections.Counter(), []
report.mkdir(parents=True, exist_ok=True)
shutil.rmtree(report / "hang", ignore_errors=True)
hang = pathlib.Path(os.environ.get("ACCEPTANCE_HANG") or "no-such-folder")
if hang.is_dir():
    shutil.copytree(hang, report / "hang")
    problems.append("The tests took too long and were stopped. The folder hang tells what the device was doing.")
files = sorted(p for p in outputs.rglob("*") if p.parent.name != "logcat" and p.suffix in (".png", ".xml", ".txt"))
rows, sections, shots, retries = [], [], collections.defaultdict(list), []
for xml in sorted(outputs.rglob("TEST-*.xml")):
    try:
        cases = [*ET.parse(xml).getroot().iter("testcase")]
    except ET.ParseError as e:  # The tests were stopped while they wrote it.
        problems.append(f"{xml.name} cannot be read: {e}")
        continue
    for case in cases:
        name = case.get("name")
        problem = next((e for tag in ("failure", "error") if (e := case.find(tag)) is not None), None)
        skipped = case.find("skipped") is not None
        result = "❌ Failed" if problem is not None else "⚪ Skipped" if skipped else "✅ Passed"
        ran[name] += 1
        passed[name] += result.startswith("✅")
        rows.append(f"| {name} | {result} | {float(case.get('time', 0)):.0f} s |")
        lines = [f"### {result[0]} {name}", ""]
        if problem is not None:
            reason = (problem.text or "")[:1000]
            lines += ["```", reason, "```", ""]
            print(f"{name}: {reason}\n")
        mine = [f for f in files if f.name.startswith(name + "-")]
        if not any(f.suffix == ".png" and f.stat().st_size for f in mine):
            problems.append(f"{name} left no screenshot.")
        for file in mine:
            if file.name == f"{name}-retries.txt":
                retries += [f"{name}: {line}" for line in file.read_text().splitlines() if line]
                continue
            shutil.copy(file, report / file.name)
            if file.suffix == ".png":
                shots[name].append(file.name)
                lines.append(f'<img src="{file.name}" width="260" title="{file.stem}">')
            else:
                lines.append(f"\n{file.name} is in the artifact of the run.\n")
                text = file.read_text(errors="replace")
                if file.suffix == ".xml":
                    text = "\n".join(re.findall(r' (?:text|content-desc)="([^"]+)"', text))
                print(f"{file.name}:\n{text[-20000:]}\n")
        sections += lines + [""]
problems += [f"{name} did not run and pass exactly once." for name in expected | ran if not ran[name] == passed[name] == expected[name]]

others_crashed = []
if path := os.environ.get("ACCEPTANCE_CRASHES"):
    try:
        text = pathlib.Path(path).read_text(encoding="utf-8", errors="replace")
        (report / "crashes.txt").write_text(text, encoding="utf-8")
        _, ours, others_crashed = crashes.read(text)
        problems += [f"The app under test failed on its own, whatever the tests say. {crash}" for crash in ours]
        for crash in ours:
            print(f"{crash}\n{crash.text[:5000]}\n")
    except (OSError, ValueError) as e:
        problems.append(f"Nobody knows whether the app under test crashed: {e}")


def picture(name, width=130):
    return f'<a href="{name}"><img src="{name}" width="{width}"></a>'


# The list of what the app should do, with the result of each line.
# The last column names a test and, after it, the numbers of the screenshots that show the line.
checklist, named = [], set()
for line in [] if only else (module / "CHECKLIST.md").read_text(encoding="utf-8").splitlines():
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    if line.startswith("## "):
        checklist += ["", "#" + line, ""]
    elif len(cells) != 5 or not line.startswith("|"):
        continue
    elif not cells[0].isdigit():
        header = cells[0].startswith("-")
        checklist.append("| --- | --- | --- | --- | --- |" if header else "| 番号 | 操作 | こうなるべき | 結果 | 画面 |")
    else:
        number, action, result, how, tests = cells
        found = [(t, n.split()) for t, n in re.findall(r"`(\w+)`((?: \d\d)*)", tests)]
        named.update(t for t, _ in found)
        if found and all(t in others for t, _ in found):
            continue  # The page of the other variant shows this line.
        found = [(t, steps) for t, steps in found if t not in others]
        if how == "自動" and not found:
            problems.append(f"Line {number} of CHECKLIST.md names no test.")
        good = all(ran[t] == passed[t] == 1 for t, _ in found)
        pictures = []
        for test, steps in found:
            for step in steps:
                match = [s for s in shots[test] if s.startswith(f"{test}-{step}-")]
                if not match and good:
                    problems.append(f"Line {number} of CHECKLIST.md names screenshot {step} of {test}, which does not exist.")
                pictures += match
        mark = "👤 人が確認" if how != "自動" else "✅" if good else "❌"
        checklist.append(f"| {number} | {action} | {result} | {mark} | {' '.join(picture(p) for p in pictures)} |")
problems += [f"CHECKLIST.md names {t}, which does not exist." for t in sorted(named - set(expected) - others)]
if not only:
    problems += [f"CHECKLIST.md does not name {t}." for t in sorted(set(expected) - named)]


def differences():
    """What changed on the screens since main: (name, share of the screen, note)."""
    from PIL import Image, ImageChops

    # "<screenshot> <left> <top> <right> <bottom>": what changes by itself. "*" stands for any text,
    # and a negative number counts from the right or bottom edge.
    ignored = []
    if (rules := module / "ignored-areas.txt").exists():
        for rule in rules.read_text().splitlines():
            if rule and not rule.startswith("#"):
                pattern, *box = rule.split()
                ignored.append((pattern, tuple(map(int, box))))
    found = []
    old = {f.name: f for f in before.glob("*.png") if not f.name.startswith(("before-", "diff-"))}
    new = {name: report / name for names in shots.values() for name in names}
    for name in sorted(old.keys() | new.keys()):
        if name not in new or name not in old:
            if name in old:
                shutil.copy(old[name], report / f"before-{name}")
            found.append((name, 1.0, "なくなった画面" if name not in new else "新しい画面"))
            continue
        if old[name].read_bytes() == new[name].read_bytes():
            continue
        a, b = (Image.open(f).convert("RGB") for f in (old[name], new[name]))
        if a.size != b.size:
            shutil.copy(old[name], report / f"before-{name}")
            found.append((name, 1.0, f"大きさが変わった {a.size} → {b.size}"))
            continue
        changed = Image.new("L", a.size)
        for band in ImageChops.difference(a, b).split():
            changed = ImageChops.lighter(changed, band.point(lambda v: 255 if v > SHADE else 0))
        for pattern, box in ignored:
            if fnmatch.fnmatch(name, pattern + "*"):
                box = [v + size if v < 0 else min(v, size) for v, size in zip(box, 2 * a.size)]
                changed.paste(0, tuple(box))
        if not (box := changed.getbbox()):
            continue
        points = changed.histogram()[255]
        if points <= SPECKS:
            continue
        share = points / (a.width * a.height)
        print(f"changed: {name} {share:.4%} {box}")
        shutil.copy(old[name], report / f"before-{name}")
        # The new screen in grey, with every changed point in red.
        Image.composite(Image.new("RGB", b.size, "red"), b.convert("L").point(lambda v: 128 + v // 2).convert("RGB"), changed).save(
            report / f"diff-{name}"
        )
        found.append((name, share, ""))
    return found, len(new)


changes = ["## 画面の変化", ""]
if update_from:
    pass  # These screens belong to other tests than those of main.
elif before is None or not any(before.glob("*.png")):
    changes += ["mainの画像がまだないため、比べていません。", ""]
else:
    try:
        found, total = differences()
        same = total - sum(note != "なくなった画面" for _, _, note in found)
        changes += [f"mainで最後に合格したときの画像と比べました。{total}枚のうち{same}枚は変化なしです。", ""]
        print(f"{same} of {total} screens did not change.")
        for title, some in (
            ("大きな違い", [f for f in found if not f[2] and f[1] >= SMALL]),
            ("新しい画面、なくなった画面", [f for f in found if f[2]]),
            ("小さな違い(画面の0.3%未満)", [f for f in found if not f[2] and f[1] < SMALL]),
        ):
            if not some:
                continue
            changes += [f"### {title}", "", "| 画面 | 変わった割合 | 前 | 後 | 違い(赤) |", "| --- | --- | --- | --- | --- |"]
            for name, share, note in sorted(some, key=lambda f: -f[1]):
                cells = [picture(p, 200) if (report / p).exists() else "" for p in (f"before-{name}", name, f"diff-{name}")]
                changes.append(f"| {name[:-4]} | {note or f'{share:.2%}'} | {' | '.join(cells)} |")
            changes.append("")
    except Exception as e:  # The comparison is only extra information.
        print(f"The screens could not be compared: {e!r}")
        changes += [f"比べられませんでした: `{e!r}`", ""]

good = not problems and bool(expected)
print("\n".join([f"{'✅' if good else '❌'} {passed.total()} of {expected.total()} tests passed.", *problems, "", *rows, ""]))
for crash in others_crashed:
    print(f"Does not count: {crash}")
for retry in retries:
    print(f"::warning::Tried again in {retry}")
people = sum("👤" in line for line in checklist)
title = f"更新の試験の結果({update_from}から)" if update_from else "受け入れ試験の結果"
page = [
    f"# {title}{': ' + label if label else ''}{' (Android API ' + os.environ.get('ANDROID_API', '') + ')' if only else ''}",
    "",
    f"{'✅ 合格' if good else '❌ 不合格'}: {expected.total()}件の試験のうち{passed.total()}件が成功しました。"
    + (f"👤の{people}項目は自動では試せません。" if people else ""),
    *[f"- {p}" for p in problems],
    "",
]
if (report / "hang/screen.png").exists():
    page += ["止めたときの画面:", "", picture("hang/screen.png"), ""]
if retries:
    page += ["⚠️ 1回でうまくいかず、やり直した操作があります。アプリの不具合かもしれないので、原因を確かめてください。", *[f"- {r}" for r in retries], ""]
if others_crashed:
    page += [
        "次の異常終了は、ほかのアプリのものか、試験がわざと起こしたものです。合否には入れていません。",
        "",
        *[f"- `{crash}`" for crash in others_crashed],
        "",
    ]
if update_from:
    page += [
        f"公開中の{update_from}を入れて設定し、そこへ新しい版を上書きで入れて、残るべきものが残るかを試しました。"
        "どちらもソースからビルドし、**試験用の鍵で署名したもの**です。Google Playが配るファイルそのものではありません。",
        "",
    ]
if "GITHUB_RUN_ID" in os.environ:
    env = os.environ
    repo = f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}"
    page += [f"`{env.get('GITHUB_HEAD_REF') or env['GITHUB_REF_NAME']}`, [run]({repo}/actions/runs/{env['GITHUB_RUN_ID']})", ""]
if not only:
    page += [*([] if update_from else changes), "## 「こう動くべき」の一覧", *checklist, ""]
page += ["## 試験ごとの画面", ""]
(report / "README.md").write_text("\n".join(page + sections), encoding="utf-8")
if path := os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join([*page[:4], *(f"- {p}" for p in problems), *(f"- ⚠️ {r}" for r in retries), "", "| Test | Result | Time |", "| --- | --- | --- |", *rows, ""]))
if not good:
    sys.exit("The acceptance tests did not pass.")
