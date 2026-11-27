"""Benchmark prototype: churn@W per birth period, same method for every repo.

Method (matches docs/spec.md):
- first-parent walk, merges diffed against first parent, -M rename tracking, -w
- source-code files only (extension allowlist), generic + extra excludes
- blank lines never counted
- bulk commits (> BULK_FILES files or > BULK_LINES added lines): their lines are
  excluded from the denominator and deaths they cause are not counted as churn
- right-censoring: lines born less than W before the end of history are dropped
- window measured two ways: 14 calendar days, and 10 business days (weekends skipped)

Usage: python -I bench.py <repo> [--rev REV] [--by year|quarter] [--exclude PATHSPEC ...]
"""
import argparse
import datetime as dt
import json
import re
import subprocess
from array import array
from collections import defaultdict

CODE_EXT = "py js jsx ts tsx mjs cjs go rs java kt rb php c h cc cpp hpp cs swift scala vue svelte css scss sql sh".split()
GENERIC_EXCLUDES = ["**/node_modules/**", "**/vendor/**", "**/dist/**", "**/build/**", "**/*.min.*",
                    "**/__snapshots__/**", "**/*.generated.*", "**/*_pb2.py", "**/*.pb.go", "**/migrations/**"]
BULK_FILES, BULK_LINES = 200, 5000
HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
BANDS = [("<1h", 3600), ("1-24h", 86400), ("1-3d", 3 * 86400), ("3-7d", 7 * 86400), ("7-14d", 14 * 86400)]
SKIP = -1  # origin marker for lines we never count (blank, bulk-born)

ap = argparse.ArgumentParser()
ap.add_argument("repo")
ap.add_argument("--rev", default="HEAD")
ap.add_argument("--by", default="year")
ap.add_argument("--exclude", nargs="*", default=[])
ap.add_argument("--json", action="store_true")
args = ap.parse_args()

pathspec = ["--"] + [f":(glob)**/*.{e}" for e in CODE_EXT] + \
           [f":(exclude,glob){g}" for g in GENERIC_EXCLUDES + args.exclude]
cmd = ["git", "-C", args.repo, "log", "--first-parent", "--reverse", "-p", "--unified=0", "--no-color",
       "-M", "-w", "--no-ext-diff", "--diff-merges=first-parent",
       "--format=@@@C %ct %(trailers:key=Co-authored-by,valueonly,separator=%x7C)", args.rev] + pathspec

# ---- parse into per-commit lists of file diffs, then apply ----
commits_ts = array("q")
commit_ai = []
files: dict[bytes, array] = {}


def period_of(ts):
    d = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    return str(d.year) if args.by == "year" else f"{d.year}-Q{(d.month - 1) // 3 + 1}"


# deaths/births are recorded raw, censoring + business days computed at the end
births = defaultdict(int)          # (commit_idx) -> counted born lines
deaths = []                        # (birth_commit_idx, death_ts)
bulk_commits = 0
AI_RE = re.compile(rb"claude|copilot|cursor|codex|gemini|devin|aider|anthropic|openai", re.I)


def apply_commit(ci, ts, fdiffs):
    global bulk_commits
    added = sum(sum(1 for l in fd[3] if True) for fd in fdiffs)
    bulk = len(fdiffs) > BULK_FILES or added > BULK_LINES
    bulk_commits += bulk
    for old_path, new_path, hunks, plus_lines in fdiffs:
        if old_path is not None and old_path in files:
            arr = files.pop(old_path) if old_path != new_path else files[old_path]
        else:
            arr = array("i")
        pi = len(plus_lines)
        for os_, ol, ns, nl in reversed(hunks):
            start = os_ if ol == 0 else os_ - 1
            if ol and not bulk:
                for origin in arr[start:start + ol]:
                    if origin != SKIP:
                        deaths.append((origin, ts))
            new = plus_lines[pi - nl:pi]
            pi -= nl
            if bulk:
                arr[start:start + ol] = array("i", [SKIP]) * nl
            else:
                vals = array("i", (SKIP if not l.strip() else ci for l in new))
                arr[start:start + ol] = vals
                births[ci] += sum(1 for v in vals if v != SKIP)
        if new_path is not None:
            files[new_path] = arr


proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=1 << 20)
fdiffs, cur = [], None
ci, ts = -1, 0


def close_file():
    global cur
    if cur is not None:
        fdiffs.append(cur)
    cur = None


for line in proc.stdout:
    c = line[:1]
    if c == b"+":
        if line.startswith(b"+++ "):
            p = line[4:].rstrip(b"\n")
            cur[1] = None if p == b"/dev/null" else p[2:]
        else:
            cur[3].append(line[1:])
        continue
    if c == b"-":
        if line.startswith(b"--- "):
            p = line[4:].rstrip(b"\n")
            cur[0] = None if p == b"/dev/null" else p[2:]
        continue
    if c == b"@":
        if line.startswith(b"@@@C "):
            close_file()
            if ci >= 0:
                apply_commit(ci, ts, fdiffs)
            fdiffs = []
            parts = line[5:].rstrip(b"\n").split(b" ", 1)
            ts = int(parts[0])
            commits_ts.append(ts)
            commit_ai.append(bool(len(parts) > 1 and AI_RE.search(parts[1])))
            ci = len(commits_ts) - 1
            continue
        m = HUNK.match(line)
        if m:
            a, b, cc, d = m.groups()
            cur[2].append((int(a), 1 if b is None else int(b), int(cc), 1 if d is None else int(d)))
        continue
    if line.startswith(b"diff --git"):
        close_file()
        # default paths from header (covers pure renames / mode changes with no ---/+++)
        m = re.match(rb"diff --git a/(.*) b/(.*)\n", line)
        cur = [m.group(1), m.group(2), [], []] if m else [None, None, [], []]
    elif line.startswith(b"rename from "):
        cur[0] = line[12:].rstrip(b"\n")
    elif line.startswith(b"rename to "):
        cur[1] = line[10:].rstrip(b"\n")
    elif line.startswith(b"new file mode"):
        cur[0] = None
    elif line.startswith(b"deleted file mode"):
        cur[1] = None
close_file()
if ci >= 0:
    apply_commit(ci, ts, fdiffs)
proc.wait()

# ---- aggregate ----
end_ts = commits_ts[-1]
day0 = dt.date.fromtimestamp(commits_ts[0]) - dt.timedelta(days=1)
ndays = (dt.date.fromtimestamp(end_ts) - day0).days + 2
cum = array("i", [0]) * ndays
for i in range(1, ndays):
    cum[i] = cum[i - 1] + ((day0 + dt.timedelta(days=i)).weekday() < 5)


def dayi(t):
    return (dt.date.fromtimestamp(t) - day0).days


def bd_age(t0, t1):
    return cum[dayi(t1)] - cum[dayi(t0)]


W_CAL, W_BD = 14 * 86400, 10
rows = defaultdict(lambda: defaultdict(int))
for c, n in births.items():
    t = commits_ts[c]
    p = period_of(t)
    if end_ts - t >= W_CAL:
        rows[p]["born_cal"] += n
    if bd_age(t, end_ts) >= W_BD:
        rows[p]["born_bd"] += n
for c in range(len(commits_ts)):
    rows[period_of(commits_ts[c])]["commits"] += 1
    rows[period_of(commits_ts[c])]["ai_commits"] += commit_ai[c]
for origin, dts in deaths:
    t = commits_ts[origin]
    p = period_of(t)
    age = dts - t
    if end_ts - t >= W_CAL and age <= W_CAL:
        rows[p]["churn_cal"] += 1
        for name, lim in BANDS:
            if age <= lim:
                rows[p][name] += 1
                break
    if bd_age(t, end_ts) >= W_BD and bd_age(t, dts) <= W_BD:
        rows[p]["churn_bd"] += 1

out = []
tot = defaultdict(int)
for p in sorted(rows):
    r = rows[p]
    for k, v in r.items():
        tot[k] += v
    out.append((p, r))
out.append(("ALL", tot))
if args.json:
    print(json.dumps({p: dict(r) for p, r in out}))
else:
    print(f"{args.repo}  rev={args.rev}  commits={len(commits_ts)} bulk={bulk_commits}")
    print(f"{'period':8} {'commits':>7} {'ai%':>4} {'born':>9} {'churn14d':>8} {'churn10bd':>9}  "
          + " ".join(f"{b:>6}" for b, _ in BANDS))
    for p, r in out:
        cal = r["churn_cal"] / r["born_cal"] if r["born_cal"] else float("nan")
        bd = r["churn_bd"] / r["born_bd"] if r["born_bd"] else float("nan")
        ai = r["ai_commits"] / r["commits"] if r["commits"] else 0
        bands = " ".join(f"{(r[b] / r['churn_cal'] if r['churn_cal'] else 0):6.0%}" for b, _ in BANDS)
        print(f"{p:8} {r['commits']:7} {ai:4.0%} {r['born_cal']:9} {cal:8.1%} {bd:9.1%}  {bands}")
