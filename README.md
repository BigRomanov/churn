# churn

Measure **short-term code churn** in a Git repository: the share of newly written lines that get rewritten or deleted within a short window (default: 10 business days, about two calendar weeks).

The aim is to track how healthy an AI-assisted development process is. Code that sticks is a sign of a good process. Code that is rewritten within days points to rework that escaped review.

> **Status:** design and prototype. The production CLI is not built yet.

## How it works

`churn` walks the first-parent history of a branch and records when each line was born and when it died:

- **Born:** the line is added by a commit that lands on the branch.
- **Died:** a later commit modifies or deletes the line.
- **Churned:** the line died within the window.

```
churn rate = lines born in a period that died within the window
             ───────────────────────────────────────────────────
             lines born in that period whose full window has been observed
```

A few rules keep the number meaningful:
- Lines too young to have a full window are left out, not counted as survivors.
- Renames are tracked, and whitespace-only edits are ignored.
- Generated, vendored and bulk-formatted code is filtered out.
- Results are broken down by how old the line was when it died (`<1h`, `1–24h`, `1–3d`, `3–7d`, `7–14d`), so quick in-session fix-ups don't hide longer-term rework.

## Planned usage

```sh
churn analyze <repo> --branch main --window 10bd --holidays UA --format html --out report.html
churn compare <repo> --a "phase:q1" --b "phase:q2"
churn bench  <repo> --refs refs.yaml      # same pipeline over reference repos
```

## Prototype

The prototypes are standalone Python 3.11+ scripts that use only the standard library:

```sh
python3 prototype/bench.py /path/to/repo --rev main --by quarter
```

`prototype/bench.py` prints churn@14d and churn@10bd per period, plus the breakdown by age at death. `prototype/proto.py` is the minimal throughput benchmark.

Performance on an Apple Silicon Mac:
- About 10k commits are processed in 4–12 s.
- git's diff generation is the bottleneck. Running git in parallel over chunks of history makes it about 4x faster.

## Docs

- [docs/research.md](docs/research.md): prior work, including Nagappan & Ball, SZZ, GitClear, DORA rework rate and studies of AI agents' pull requests.
- [docs/spec.md](docs/spec.md): the full v0.1 spec, covering metrics, the line-tracking engine, performance design, cohorts, CLI and milestones.
- [docs/benchmarks.md](docs/benchmarks.md): reference churn numbers from open-source repos, measured with the same method.

## Caveats

Churn is a team process signal, not a measure of individual performance. It rises naturally during greenfield and exploratory work, and it can be gamed by simply not fixing things. Always read it alongside throughput and the age breakdown.
