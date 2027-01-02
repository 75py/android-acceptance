#!/usr/bin/env python3
"""Breaks the app on purpose, to see whether the tests notice, and tells when that has to be done.

Run it from the root of the app's repository. The breaks are in <module>/breaks.json, a list of
{"id", "what": in words, "expect": [tests that must fail], "edits": [[file, text that is there once, new text]]}.

  verify                          Every break of every module fits the code, and the tests it expects exist.
  list all|needed|<id>,...        "<module>=[ids]" for the matrix of a workflow.
  apply <module> <id>             Breaks the app.
  check <module> <id> <report>    Fails unless every expected test failed. Prints why each test failed and
                                  whether something crashed. Read these reasons: a test can fail for another one.
                                  <report> is the README.md of acceptance-report.py. The logs are beside it.
  pull-request                    Fails when the pull request changes the tests or the breaks, and the breaks that
                                  this needs were not noticed in a run of break-check.yml with the same tests.
  table                           Reads job logs from stdin and prints the results as a Markdown table.

What is needed: each break that is new or different, and for each test that now does something different at least
one break that it has to notice. A test also changes with a function, a constant or a setup that it uses.

"list needed" and "pull-request" read from GitHub with gh, and need GH_TOKEN.
"""
import base64
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.parse

WORKFLOW = "break-check.yml"
COMMENT = re.compile(r'("""[\s\S]*?"""|"(?:\\.|[^"\\\n])*")|/\*[\s\S]*?\*/|//[^\n]*')
WORDS = r"(?:(?:private|protected|internal|public|override|inline|suspend|operator|infix|abstract|open|data|enum) )*"
BLANK = re.compile(r'("""[\s\S]*?"""|"(?:\\.|[^"\\\n])*")|\s+')
DECLARATION = re.compile(
    rf"^(?: {{0,8}}{WORDS}fun (?:<[^>]+> )?(?:[\w.<>?]+\.)?(\w+)"  # Also the functions of a companion object.
    rf"| {{0,4}}{WORDS}(?:const val|val|var|class|object|interface) (\w+)"
    rf"| {{0,4}}{WORDS}(companion) object\b"
    rf"| {{8}}{WORDS}(?:const )?val ([A-Z][A-Z0-9_]*)\b)"  # In a function, a name with small letters is a local one.
)
SETUP = re.compile(r"@(?:get:)?(?:Before|BeforeClass|After|AfterClass|Rule|ClassRule)\b")


def modules():
    return sorted(str(p.parent) for p in pathlib.Path().glob("*/breaks.json"))


def breaks_of(module):
    listed = json.loads(pathlib.Path(module, "breaks.json").read_text(encoding="utf-8"))
    breaks = {b["id"]: b for b in listed}
    if len(breaks) != len(listed):
        sys.exit(f"{module}/breaks.json uses an id twice")
    return breaks


def broken(b):
    """The new content of each file that the break changes."""
    files = {}
    for path, old, new in b["edits"]:
        text = files.get(path) or pathlib.Path(path).read_text(encoding="utf-8")
        if text.count(old) != 1:
            raise ValueError(f"the text to replace is {text.count(old)} times in {path}")
        files[path] = text.replace(old, new)
    return files


def is_test_code(path, module):
    """Whether the file can change what the tests of the module notice."""
    script = module != "update" and re.fullmatch(r"scripts/[^/]*-test\.py", path)
    return bool(script) or path.startswith(f"{module}/src/") and path.endswith(".kt")


def declarations(files):
    """The code of each function, constant, class and import in {path: text}, without comments. Equal names are put together."""
    found, everything = {}, set()
    for path, text in sorted(files.items()):
        if path.endswith(".py"):
            for name in re.findall(r'^NAME = "(\w+)"', text, re.M):
                found[name] = "@Test " + text
            continue
        name, outer, waiting, here, imports = "", "", [], {}, {}
        depth, in_object = 0, False
        for line in COMMENT.sub(lambda m: m[1] or "", text).splitlines():
            if m := re.match(r"import [\w.`]*?([\w`]+|\*)(?: as (\w+))?\s*$", line):
                imported = (m[2] or m[1]).strip("`")
                if imported == "*":
                    everything.add(line.strip())  # Anything can come from a package that is imported as a whole.
                else:
                    imports[imported] = line.strip()
                continue
            if line.startswith("package "):
                continue
            if re.match(r"\s*@\w", line) and not re.search(r"\b(fun|val|var|class|object) ", line):
                waiting.append(line)  # An annotation belongs to what comes after it.
                continue
            plain = re.sub(r"^(\s*)(?:@[\w:]+(?:\([^)]*\))? )+", r"\1", line)
            if m := DECLARATION.match(plain):
                inside, name = name, next(filter(None, m.groups()))
                depth, before = len(line) - len(line.lstrip()), depth
                if before == 4 and depth > 4 and not in_object:
                    here[inside] += f"\n// {name}"  # A function in a function. What follows it belongs to both.
                    depth = before
                else:
                    in_object = bool(re.search(r"\b(?:class|object|interface)\b", plain))
                if m := re.match(rf"{WORDS}class (\w+)", plain):
                    outer = m[1]
                elif "@Test" in "".join([*waiting, line]):
                    line += f" // {outer}"  # The class of a test can change it, such as with another superclass.
                elif outer and re.match(r" {4}(?! )[\w ]*\bva[lr] ", plain):
                    here[outer] += f"\n// {name}"  # It gets its value for every test, also for those that do not use it.
            elif re.match(r" {0,4}init \{", line):
                name = outer
            here[name] = here.get(name, "") + "\n" + "\n".join([*waiting, line])
            waiting = []
        for name, code in here.items():
            used = sorted(imports[word] for word in set(re.findall(r"\w+", code)) & imports.keys())
            found[name] = "\n".join(filter(None, [found.get(name), code, *used]))
    found[""] = "\n".join([found.get("", ""), *sorted(everything)])
    # Spaces only matter in a text.
    return {name: BLANK.sub(lambda m: m[1] or " ", text).strip() for name, text in found.items()}


def tests_in(code):
    return {name for name, text in code.items() if re.search(r"@Test\b", text)}


def affected(before, after):
    """The tests that do something different now."""
    names = before.keys() | after.keys()
    changed = {name for name in names if before.get(name) != after.get(name)}
    uses = {name: set(re.findall(r"\w+", after.get(name, ""))) & names for name in names}
    is_setup = lambda text: bool(SETUP.search(text))
    if any(is_setup(text) and not is_setup(after.get(name, "")) for name, text in before.items()):
        return tests_in(after)  # Something that ran for every test does not any more.
    setup = {name for name, text in after.items() if SETUP.search(text)} | {""}
    result = set()
    for test in tests_in(after):
        seen, todo = set(), {test} | setup & after.keys()
        while todo:
            name = todo.pop()
            seen.add(name)
            # A test that is named in another one is not run by it.
            todo |= {n for n in uses[name] if n not in tests_in(after)} - seen
        if seen & changed:
            result.add(test)
    return result


def needed(old, new, before, after):
    """The ids of the breaks that have to be tried. Verify makes sure that there is one for each test."""
    content = lambda b: b and (sorted(b["expect"]), b["edits"])
    ids = {id for id, b in new.items() if content(old.get(id)) != content(b)}
    for test in sorted(affected(before, after)):
        able = [id for id, b in new.items() if test in b["expect"]]
        if able and not ids & set(able):
            # Prefer a break that is about few tests, so that it says something about this one.
            ids.add(min(able, key=lambda id: len(new[id]["expect"])))
    return [id for id in new if id in ids]


def gh(path, *options):
    run = subprocess.run(["gh", "api", *options, f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"], capture_output=True, text=True)
    if run.returncode:
        raise OSError(f"GitHub did not answer {path}: {run.stderr.strip()}")
    return json.loads(run.stdout)


def files_at(commit):
    """{path: id of the content}"""
    tree = gh(f"git/trees/{commit}?recursive=1")
    if tree["truncated"]:
        sys.exit("The repository has too many files")
    return {f["path"]: f["sha"] for f in tree["tree"] if f["type"] == "blob"}


def text_of(blob):
    return base64.b64decode(gh(f"git/blobs/{blob}")["content"]).decode("utf-8")


def needed_since(base, head):
    """{module: ids} for the changes from base to head, and the files that they are about."""
    fork = gh(f"compare/{base}...{head}?per_page=1")["merge_base_commit"]["sha"]
    old, new = files_at(fork), files_at(head)
    result, about = {}, set()
    for module in sorted({p.split("/")[0] for p in new if re.fullmatch(r"[^/]+/breaks\.json", p)}):
        source = f"{module}/breaks.json"
        code = [p for p in old.keys() | new.keys() if is_test_code(p, module)]
        if all(old.get(p) == new.get(p) for p in [source, *code]):
            continue
        about |= {source, *code}
        read = lambda files: {p: text_of(files[p]) for p in code if p in files}
        before = {b["id"]: b for b in json.loads(text_of(old[source]))} if source in old else {}
        after = {b["id"]: b for b in json.loads(text_of(new[source]))}
        result[module] = needed(before, after, declarations(read(old)), declarations(read(new)))
    return result, about


def noticed_on(branch, head, about):
    """{module/id: link} of the breaks that were noticed on the branch by the same tests."""
    wanted, found = files_at(head), {}
    for run in gh(f"actions/workflows/{WORKFLOW}/runs?per_page=50&branch={urllib.parse.quote(branch, safe='')}")["workflow_runs"]:
        try:
            tried = files_at(run["head_sha"])
        except OSError:
            continue  # The commit is gone.
        if any(tried.get(p) != wanted.get(p) for p in about):
            continue
        for page in range(1, 4):
            jobs = gh(f"actions/runs/{run['id']}/jobs?per_page=100&page={page}")["jobs"]
            for job in jobs:
                if job["conclusion"] == "success":
                    found.setdefault(job["name"], job["html_url"])
            if len(jobs) < 100:
                break
    return found


def verify():
    problems, count = [], 0
    for module in modules():
        code = {str(p): p.read_text(encoding="utf-8") for p in pathlib.Path(".").glob("**/*") if is_test_code(str(p), module)}
        tests = tests_in(declarations(code))
        for id, b in breaks_of(module).items():
            count += 1
            try:
                broken(b)
            except (OSError, ValueError) as e:
                problems.append(f"{module}/{id}: {e}")
            problems += [f"{module}/{id}: there is no test {t}" for t in b["expect"] if t not in tests]
        unguarded = set(tests) - {t for b in breaks_of(module).values() for t in b["expect"]}
        problems += [f"{module}: no break in breaks.json is for the test {t}" for t in sorted(unguarded)]
    for problem in problems:
        print(f"::error::{problem}")
    print(f"{count} breaks looked at, {len(problems)} problems.")
    sys.exit(bool(problems))


def list_ids(which):
    if which == "needed":
        since = needed_since(os.environ.get("BASE", "main"), os.environ["GITHUB_SHA"])[0]
        chosen = since
    else:
        chosen = {m: [id for id in breaks_of(m) if which == "all" or id in which.split(",")] for m in modules()}
        if which != "all" and (unknown := set(which.split(",")) - {id for ids in chosen.values() for id in ids}):
            sys.exit(f"There is no break {', '.join(sorted(unknown))}")
    for module in modules():
        print(f"{module}={json.dumps(chosen.get(module, []))}")


def why(name, text, folder):
    """The first line of the failure, and the processes that crashed during the test."""
    found = re.search(rf"^### ❌ {name}\n+```\n(.*)", text, re.M)
    log = folder / f"{name}-log.txt"
    lines = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    crashed = sorted(set(re.findall(r"FATAL EXCEPTION.*\n.*Process: ([\w.:]+)", lines)))
    if "FATAL EXCEPTION" in lines and not crashed:
        crashed = ["unknown"]
    return {"reason": found[1].strip()[:200] if found else "", "crashed": crashed}


def check(module, id, report):
    b, report = breaks_of(module)[id], pathlib.Path(report)
    text = report.read_text(encoding="utf-8") if report.exists() else ""
    results = [r for r in re.findall(r"^### (✅|❌|⚪) (\w+)$", text, re.M) if r[0] != "⚪"]  # A skipped test noticed nothing.
    failed = [name for mark, name in results if mark == "❌"]
    missed = [name for name in b["expect"] if name not in failed]
    reasons = {name: why(name, text, report.parent) for name in failed}
    line = {"module": module, "id": id, "what": b["what"], "expect": b["expect"], "ran": len(results), "failed": failed, "why": reasons}
    line["hung"] = (report.parent / "hang").exists()
    print("BREAK-RESULT " + json.dumps(line, ensure_ascii=False))
    if not results:
        sys.exit("No test ran")
    if line["hung"]:
        sys.exit("The tests were stopped because they took too long, so nobody knows what they noticed")
    if missed:
        sys.exit(f"Not noticed by {missed}")


def pull_request():
    pull = json.loads(pathlib.Path(os.environ["GITHUB_EVENT_PATH"]).read_text())["pull_request"]
    head = pull["head"]
    since, about = needed_since(pull["base"]["sha"], head["sha"])
    wanted = [f"{module}/{id}" for module, ids in since.items() for id in ids]
    if not wanted:
        return print("The pull request changes no test that a break is for.")
    found = noticed_on(head["ref"], head["sha"], about)
    for name in wanted:
        print(f"{'noticed' if name in found else 'MISSING'}  {name}  {found.get(name, '')}")
    if missing := [name for name in wanted if name not in found]:
        print(
            f"::error::The tests changed, but it was not tried whether they still notice {', '.join(missing)}. "
            f"Run {WORKFLOW} on the branch {head['ref']}, read why each test failed, and then run this job again."
        )
        sys.exit(1)


def table():
    print("| 壊し方 | 失敗した試験と理由 | 結果 |\n| --- | --- | --- |")
    for line in sys.stdin:
        if "BREAK-RESULT {" not in line:
            continue
        b = json.loads(line.split("BREAK-RESULT ", 1)[1])
        failed, ran = b["failed"], b["ran"]
        missed = [name for name in b["expect"] if name not in failed]
        if not ran:
            verdict = "試験が動かなかった"
        elif b.get("hung"):
            verdict = "時間切れで止めた(気づいたかは不明)"
        elif not b["expect"]:
            # No test is expected to notice, so a failure has most likely another reason.
            verdict = "画像の比較で見る" + ("(予想外の試験が失敗。理由を確かめる)" if failed else "")
        elif missed:
            verdict = "見逃した: " + "、".join(f"`{name}`" for name in missed)
        else:
            verdict = "気づいた"
        if ran and len(failed) == ran:
            verdict += "(全試験が失敗。壊し方を確かめる)"
        shown = []
        for name in failed:
            detail = b["why"][name]["reason"].replace("|", "\\|")
            if crashed := b["why"][name]["crashed"]:
                detail += f" **異常終了: {', '.join(crashed)}**"
            shown.append(f"`{name}`{'' if name in b['expect'] else '(予想外)'} {detail}".strip())
        if any(reason["crashed"] for reason in b["why"].values()):
            verdict += "(異常終了あり。理由を確かめる)"
        print(f"| {b['what']} (`{b['module']}/{b['id']}`) | {'<br>'.join(shown) or 'なし'} | {verdict} |")


def apply(module, id):
    breaks = breaks_of(module)
    if id not in breaks:
        sys.exit(f"There is no break {module}/{id}")
    for path, text in broken(breaks[id]).items():
        pathlib.Path(path).write_text(text, encoding="utf-8")


COMMANDS = {"verify": verify, "list": list_ids, "apply": apply, "check": check, "pull-request": pull_request, "table": table}
if __name__ == "__main__":
    command, *args = sys.argv[1:] or ["help"]
    if command not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[command](*args)
