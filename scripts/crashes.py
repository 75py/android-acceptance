"""Reads what look-for-crashes.sh wrote down."""
import collections
import dataclasses
import re

KINDS = {"crash": "crashed", "native_crash": "crashed in native code", "anr": "stopped answering"}


@dataclasses.dataclass
class Crash:
    kind: str
    process: str
    ours: bool
    reason: str
    time: str = ""
    text: str = ""

    @property
    def on_purpose(self):
        """A test did it with "am crash"."""
        return "shell-induced crash" in (self.text + self.reason).lower()

    def __str__(self):
        return f"{self.process} {KINDS[self.kind]}{' at ' + self.time if self.time else ''}: {self.reason}"


def read(text):
    """(package of the app, its crashes, the other crashes). Fails when something could not be read."""
    app = re.match(r"App under test: ([\w.]+)\nIts other processes: ([^\n]*)\n", text)
    records = re.split(r"^Record: (?:data|system)_app_\w+\n", text.partition("\nEvents:\n")[0], flags=re.M)[1:]
    if not app or not text.endswith("Everything was read.\n") or len(records) != 6 or any("Drop box contents:" not in r for r in records):
        raise ValueError("Android did not tell which apps crashed")
    app, named = app[1], app[2].split()
    found = []

    def belongs(process):
        return process == app or process.startswith(app + ":") or process in named

    entry = r"^={20,}\n(\S+ \S+) (?:data|system)_app_(crash|native_crash|anr) \(([^\n]*)\)\n(.*?)(?=^={20,}\n|\Z)"
    for time, kind, about, body in re.findall(entry, "\n".join(records), re.M | re.S):
        head, _, rest = body.partition("\n\n")
        process = re.search(r"^Process: (.+)$", head, re.M)
        process = process[1].strip() if process else f"unknown ({about})"
        # A process can have any name. The packages that run in it are what counts.
        packages = re.findall(r"^Package: ([\w.]+)", head, re.M)
        for line in (r"^Subject: (.+)$", r"^(signal \d.*)$", r"^Caused by: (.+)$", r"^(.*\w.*)$"):
            if reasons := re.findall(line, rest if line.startswith("^(.*") else body, re.M):
                break
        # The first line only tells where it was noticed, and the last cause what it was.
        reason = (reasons or [""])[-1 if "Caused" in line else 0].strip()
        found.append(Crash(kind, process, app in packages or belongs(process), reason, time, body))
    events = []
    for event, values in re.findall(r"am_(crash|anr) *(?:\( *\d+\))?: \[([^\n]*)\]", text.partition("\nEvents:\n")[2]):
        # User, PID, process, flags, and then the reason.
        _, _, process, _, reason = (values.split(",", 4) + [""] * 5)[:5]
        events.append(Crash(event, process, belongs(process), reason))
    # Tests can empty the events, and Android can still be writing the record. So what one of them misses, the other tells.
    recorded = collections.Counter((c.kind == "anr", c.process, c.on_purpose) for c in found)
    for c in events:
        same = (c.kind == "anr", c.process, c.on_purpose)
        if recorded[same]:
            recorded[same] -= 1
        else:
            found.append(c)
    return app, [c for c in found if c.ours and not c.on_purpose], [c for c in found if not c.ours or c.on_purpose]
