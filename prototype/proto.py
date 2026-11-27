"""Throwaway perf prototype: stream git log -p, track line provenance, count churn@14d.

Usage: python -I proto.py <repo> [--exclude-generated] [--no-content]
"""
import re
import subprocess
import sys
import time
from array import array

repo = sys.argv[1]
no_content = "--no-content" in sys.argv
W = 14 * 86400
HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

excludes = []
if "--exclude-generated" in sys.argv:
    excludes = [":(exclude,glob)**/*.json", ":(exclude,glob)**/*.lock"]

cmd = ["git", "-C", repo, "log", "--first-parent", "--reverse", "-p", "--unified=0",
       "--no-color", "-M", "-w", "--no-ext-diff", "--format=@@@C %H %ct", "HEAD", "--", "."] + excludes

t0 = time.perf_counter()
proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=1 << 20)

files: dict[bytes, array] = {}  # path -> array of commit indices (origin per line)
commit_ts = array("q")
born = 0
dead_young = 0
dead_total = 0
cur = None  # current file array
ci = -1
ts = 0
old_path = new_path = None
pending = []  # hunks for current file: (old_start, old_len, new_start, new_len)


def flush():
    global born, dead_young, dead_total, cur
    if new_path is None and old_path is None:
        return
    if old_path is not None and old_path in files:
        arr = files.pop(old_path) if old_path != new_path else files[old_path]
    else:
        arr = array("i")
    # apply hunks bottom-up so indices stay valid
    for os_, ol, ns, nl in reversed(pending):
        start = os_ if ol == 0 else os_ - 1
        if ol:
            for origin in arr[start:start + ol]:
                dead_total += 1
                if ts - commit_ts[origin] <= W:
                    dead_young += 1
        arr[start:start + ol] = array("i", [ci]) * nl
        born += nl
    if new_path is not None:
        files[new_path] = arr


for line in proc.stdout:
    c = line[:1]
    if c == b"+" or c == b"-":
        if line.startswith(b"--- "):
            p = line[4:].rstrip(b"\n")
            old_path = None if p == b"/dev/null" else p[2:]
        elif line.startswith(b"+++ "):
            p = line[4:].rstrip(b"\n")
            new_path = None if p == b"/dev/null" else p[2:]
        # content lines: ignored in this prototype (only needed for classification)
        continue
    if c == b"@":
        if line.startswith(b"@@@C "):
            flush(); pending = []; old_path = new_path = None
            _, h, t = line.split()
            ts = int(t); commit_ts.append(ts); ci = len(commit_ts) - 1
            continue
        m = HUNK.match(line)
        if m:
            a, b, cc, d = m.groups()
            pending.append((int(a), 1 if b is None else int(b), int(cc), 1 if d is None else int(d)))
        continue
    if line.startswith(b"diff --git"):
        flush(); pending = []; old_path = new_path = None
    elif line.startswith(b"rename from "):
        old_path = line[12:].rstrip(b"\n")
    elif line.startswith(b"rename to "):
        new_path = line[10:].rstrip(b"\n")
flush()
proc.wait()
t1 = time.perf_counter()
alive = sum(len(a) for a in files.values())
print(f"commits={len(commit_ts)} born={born} dead={dead_total} dead<=14d={dead_young} "
      f"alive={alive} files={len(files)} time={t1 - t0:.1f}s")
