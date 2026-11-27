# `churn`: spec v0.1 (draft)

A CLI that measures **short-term code churn** in a Git/GitHub repository. Short-term churn is the share of newly written lines that are rewritten or deleted within a short window (default 14 days). The goal is to track how healthy an AI-assisted development process is, over time and across cohorts (AI vs human, team, period).

Background and sources are in [research.md](research.md).

---

## 1. Goals / non-goals

**Goals**
- G1. Report one headline number per repo and period: **churn rate @ W** (W = window, default 14d).
- G2. Show the trend (weekly or monthly) so the effect of process changes such as AI adoption can be seen.
- G3. Split the numbers by **cohort**: AI model (from commit trailers), author, directory, file type, phase. **All code is assumed to be AI-written** (decision 2026-11-27), so there is no AI-vs-human split.
- G4. Produce reproducible results from git history alone, with GitHub API data as optional enrichment.
- G5. Handle real repos (100k+ commits) in minutes, incrementally.

**Non-goals (v1)**
- Ranking or performance-reviewing individual developers. The tool will not show per-person leaderboards by default (see §8).
- Predicting defects or deciding whether a given change is "good".
- Semantic or AST-level diffing (planned for v2).

---

## 2. Core concept

The tool tracks the **birth** and **death** of every line.

- **Birth:** a line is added to the integration branch (default: the repo's default branch) by a *landing event*. A landing event is a commit on the first-parent chain, which covers squash merges, merge commits and direct pushes.
- **Death:** a later landing event deletes or modifies that line.
- **Age at death** = `death.landed_at − birth.landed_at`.
- **Churned @ W:** the line died with an age ≤ W.

```
churn_rate@W  =  lines born in period P that died within W
                 ────────────────────────────────────────
                 lines born in period P whose full W window has been observed
```

**Right-censoring rule:** lines born less than W before the end of the analysed history have not had a full window yet. They are left out of both numerator and denominator, and the report says how many lines were excluded this way.

### Age bands
Every churn number is also broken down by the line's age when it died: `<1h`, `1–24h`, `1–3d`, `3–7d`, `7–14d`. In the target repo, **43% of 14-day churn happens within 24 hours** and 26% within 1 hour (prototype, §3.4). Most of that is an agent fixing up its own work within a session. Keeping it separate stops it from hiding the 1–14 day "escaped rework" signal. `--grace <dur>` (default `0`) leaves deaths younger than the grace period out of the headline.

### Why first-parent / landing time
- Work-in-progress commits inside a PR branch are a normal part of iteration and shouldn't count. Walking only the first-parent chain counts what reached main. The workflow is assumed to be **no squash merges**, so history is linear commits plus occasional merge commits. In a linear history, every commit is a landing event.
- The analysed branch is configurable. The target repo's active integration branch is not its default branch, so `--branch` matters.
- Rebasing rewrites author dates. Landing time (the committer date of the first-parent commit, or `merged_at` from the GitHub API when it's available) is the time the team actually committed to the code.
- **Pre-merge churn** inside PR branches is reported separately (§4.3) as an *iteration* metric. It is not counted as quality churn.

---

## 3. Line provenance engine

### 3.1 Algorithm
1. Get a local clone with `git clone --filter=blob:none` (or use an existing path). Update it with `git fetch`.
2. Stream `git log --first-parent --reverse -p --unified=0 -M -C --no-color --format=<sentinel+metadata>`. Use `--diff-merges=first-parent` so that a merge commit's diff is taken against its first parent.
3. Keep a model for each file: an ordered list of `LineOrigin {commit_id, landed_at, author, cohort_tags}`. A run-length/rope structure keeps this compact.
4. For each hunk `-a,b +c,d`:
   - Mark the `b` old lines as dead. Emit a `Death` record holding their origin, the killing commit, the age, and a kind of `modified`/`deleted`/`reverted`.
   - Insert `d` new `LineOrigin`s for the current commit.
5. Renames and copies (`-M -C`) carry the line model over to the new path, so a move doesn't count as death plus birth.
6. Births and deaths are aggregated as they stream into a local store (SQLite or Parquet). A full blame is never recomputed.

Cost is O(total diff size). The equivalent check is `git blame` at every commit, which is far more expensive. The engine is validated against `git blame` at sampled commits in the test suite (§10).

### 3.2 Death classification
| Kind | Rule |
|---|---|
| `modified` | The hunk has both removed and added lines, and the removed line is similar to an added line (normalised Levenshtein ratio ≥ 0.5). This is GitClear's "update" and REP_CHURN's "rework". |
| `deleted` | The line is removed with no similar replacement. |
| `reverted` | The killing commit is a revert. Detected from the message (`Revert "…"`, `This reverts commit <sha>`) or a PR title, or when the new content matches the content before the birth commit. |

### 3.3 Noise filters (all on by default, each can be configured)
- **Source-code allowlist (default):** only code extensions are counted (py, ts/tsx/js, go, rs, java, …). Docs, JSON, YAML and data files are left out, which also removes most generated artefacts. `--all-files` turns this off.
- **Excluded paths:** lockfiles, `vendor/`, `node_modules/`, `dist/`, `*.min.*`, generated code (`linguist-generated` in `.gitattributes`, or a `@generated` header), snapshot files, and binaries. Uses a GitHub Linguist-compatible list plus `.churnignore`.
- **Whitespace/formatting:** use `-w` diffs, so a line whose only change is whitespace keeps its original origin.
- **Mass changes:** a commit that touches more than N files (default 200) or more than M lines (default 5,000) is flagged as `bulk`. Its deaths are reported separately and kept out of the headline number. This catches formatter runs, codemods and big find/replace changes.
- **Moves within a file:** a block that is deleted and re-added unchanged in the same commit is not counted as a death.
- **Blank and comment-only lines:** excluded from the denominator (configurable).

### 3.4 Performance (measured before implementation)

**Benchmarks.** A throwaway prototype (stream `git log -p -U0 -M -w`, track a per-file array of origin indices, count churn@14d) was run on an Apple Silicon Mac with 12 cores, git 2.50, Python 3.11:

| Repo | First-parent commits | Diff stream | git alone | Python alone (from file) | End-to-end, serial |
|---|---|---|---|---|---|
| the target repo (`HEAD`) | 3,137 | 144 MB | 6.2 s | – | 6.4 s |
| the target repo, generated files excluded | 3,074 | – | – | – | 3.2 s |
| react (local) | 13,167 | – | – | – | 9.2 s |
| n8n (local) | 10,799 | 265 MB | 11.3 s | 2.9 s | 11.9 s |

Two checks back these numbers up:
- **Correctness:** at the target repo HEAD the tracker holds 1,577,922 live lines, against 1,569,944 actual text lines (`git grep -c`). That is 0.5% off; the gap is probably binary/text classification and `-w`, to be fixed by the M1 blame validation.
- **Memory:** Python's heap peaked at 9 MB on n8n. The 600 MB maximum RSS of a serial `git` process is mostly mmapped pack pages that build up over the stream. A 1/8 chunk of history peaks at 59 MB.

**Conclusion: git's diff generation is the bottleneck, not Python.** The Python consumer handles about 90 MB/s; git produces about 24 MB/s.

**Design decisions that follow:**
1. **Parallel diff producers, sequential consumer.** Get the first-parent list with `git rev-list --first-parent --reverse`. Split it into K contiguous chunks and run `git diff-tree --stdin -p -U0 -M -w --root --diff-merges=first-parent` for each one at the same time. Each chunk writes to a temp file or pipe. Line provenance has to be applied in order, so a single consumer reads the chunks in sequence.
   *Measured on n8n:* K=1 took 13.3 s, K=4 5.8 s, K=8 3.4 s, K=12 3.2 s. End-to-end is about 4 s, against 12 s serial. Default K = `min(cpu_count, 8)`.
   *Caveat:* output bytes differed slightly between K values (257.47 vs 257.51 MB). Before relying on parallel mode, check that it matches serial output exactly; merge-commit handling in `diff-tree` is the likely cause.
2. **Push excludes into git.** Excluded paths are passed as `:(exclude)` pathspecs, so git never diffs generated, lockfile or vendored content. On the target repo this halved the runtime, because about 40% of all added lines are generated JSON/API docs.
3. **Incremental checkpoints.** Persist the engine state (per-file origin arrays, commit table and running aggregates) every N commits and at the end. In the target repo the state is about 1.6M live lines, a few MB compressed. A rerun only processes new commits, which takes seconds.
   *History rewrites:* if a stored commit is no longer an ancestor of the branch, roll back to the newest checkpoint that still is, and replay from there.
4. **Lazy content work.** Provenance needs only hunk headers. Line *content* is read only when classifying `modified` vs `deleted` (similarity) and spotting content-based reverts, and only for hunks that actually remove lines.
5. **Compact state.** Each file's origins are kept as `array('i')` of commit indices (4 bytes per live line), not Python objects. Run-length encoding is an optional extra for very large files.
6. **Escape hatch.** The engine sits behind a narrow interface (`apply(commit, file_diffs) -> deaths`). If repos with more than about 500k commits are ever needed, that one module can be rewritten in Rust (PyO3).

**Projected scale** at about 1k commits/s parallel, assuming n8n-like diff density:

| First-parent commits | First run | Incremental rerun |
|---|---|---|
| 10k | ~5 s | ~1 s |
| 100k | ~1–2 min | ~1 s |
| 1M | ~15–25 min | ~1 s |

Diff density varies a lot between repos. Runtime tracks diff bytes more than commit count.

---

## 4. Metrics

### 4.1 Headline
| Metric | Definition |
|---|---|
| **Churn rate @W** | §2. Reported overall and split by death kind (`modified` / `deleted` / `reverted`). |
| **Revert rate** | Share of landing events, plus share of lines, that are reverted within W. |
| **Rework ratio** | `modified / (modified + deleted)` among churned lines (REP_CHURN-style). Low values mean code is being regenerated rather than repaired. Shown for information only, not judged good or bad. |

### 4.2 Supporting
- **Survival curve:** a Kaplan–Meier estimate of line survival over 0–90 days, with median line lifetime and the share of lines alive at 7, 14, 30 and 90 days. This handles censoring properly and doesn't depend on the choice of W.
- **Churn by window:** churn rates at 3, 7, 14, 30 and 90 days, so users can see how sensitive the result is to W.
- **Follow-up fix rate:** share of landing events whose W-window contains a later event that both (a) kills their lines and (b) looks like a fix (message or PR title matches `fix|bug|hotfix|regression`, or the PR is linked to a bug-labelled issue).
- **Hotspots:** the top files and directories by churned lines and by churn rate (with a minimum-volume threshold).
- **Self vs cross churn:** whether the line was killed by its own author (iterating) or by someone else (cleaning up). AI-attributed lines are treated as belonging to the human driver or reviewer.

### 4.3 Pre-merge iteration (optional, needs GitHub API or PR refs)
This metric doesn't apply to repos that commit straight to the integration branch, where it is replaced by the `<1h` / `1–24h` age bands (§2). It is deferred until a repo with PR branches is in scope. For each PR, compare the full commit history with the final diff and measure the share of lines written inside the PR that didn't survive to merge. This is an indicator of iteration effort. It is *not* a quality penalty, and it is shown in its own section.

---

## 5. Cohorts and AI attribution

Each landing event gets tags. Every metric can be grouped by any tag.

| Tag | Source |
|---|---|
| `model` | From the `Co-Authored-By:` trailer, normalised (e.g. `Claude Opus 5.5`, `Claude Opus 4.6`); `unknown` when there's no trailer. In the target repo, about 1,250 commits carry model trailers, which makes it possible to compare churn across model versions. |
| `author`, `team` | Git author identity, merged using `.mailmap`; team from a CODEOWNERS or `teams.yaml` mapping. |
| `path`, `lang` | Top-level directory; language from extension. |
| `period` | Calendar week or month of birth. |
| `phase` (manual) | User-defined date ranges, e.g. `pre-ai: ..2025-03-01`, `ai-pilot: 2025-03-01..2025-06-01`. |

**Comparisons need controls.** When comparing cohorts, the report also shows each cohort's median change size, file-type mix and greenfield ratio (share of lines added to files less than 30 days old). This makes claims like "model X churns more" checkable against the confounders listed in research.md §4. Model versions also line up with calendar time, so model and project phase are confounded.

---

## 6. Interface

```
churn analyze <repo>                   # path, or GitHub URL / owner/name
  --window 10bd                        # W; bd = business days (skips weekends+holidays); also h/d/w
  --holidays UA                        # holiday calendar country (+ custom dates in churn.yaml)
  --since 2025-01-01 --until 2026-11-01
  --branch main                        # default: repo default branch
  --group-by period:week,ai            # cohort dims
  --phases phases.yaml
  --github-token $GITHUB_TOKEN         # optional enrichment (PR merged_at, labels, pre-merge)
  --format table|json|csv|html
  --out report.html
  --config churn.yaml                  # excludes, AI patterns, thresholds

churn compare <repo> --a "phase:pre-ai" --b "phase:ai"      # side-by-side with confidence intervals
churn explain <repo> --file src/foo.ts                      # per-line birth/death timeline for debugging
```

- **Caching:** the provenance store is kept in `~/.cache/churn/<repo-hash>/`. Later runs process only new commits.
- **Exit code / CI mode:** `--fail-above 0.12` lets the tool act as a soft gate. The docs will discourage using this per PR.

### Output (JSON excerpt)
```json
{
  "repo": "acme/api", "window_days": 14, "period": ["2025-01-01","2026-11-01"],
  "headline": {"churn_rate": 0.083, "ci95": [0.079, 0.087],
               "by_kind": {"modified": 0.051, "deleted": 0.024, "reverted": 0.008},
               "revert_rate_events": 0.021, "rework_ratio": 0.68,
               "censored_lines": 18234},
  "series": [{"period": "2025-W01", "cohort": {"ai": "claude"}, "born": 4210, "churned": 377, "rate": 0.0896}],
  "hotspots": [...], "survival": {...}, "excluded": {"bulk_commits": 12, "generated_lines": 91822}
}
```

The HTML report has a trend chart with cohort lines, a survival curve, a hotspots table, phase comparison, and a "caveats" panel that lists the active filters and how much was excluded.

---

## 7. Statistics
- Confidence intervals come from a bootstrap that resamples **landing events**, not individual lines, because lines in the same commit are correlated.
- When a cohort has fewer than 30 landing events or fewer than 2,000 born lines, the report flags it as "insufficient data".
- `compare` reports the difference in churn rate with its CI. It also runs an optional logistic regression with controls: `churned ~ cohort + log(change_size) + lang + greenfield`.

---

## 8. Guardrails (responsible-use design)

Because churn can be gamed (Goodhart's law), and because the research shows it is heavily confounded:
1. The defaults are team-level and cohort-level. Per-author breakdowns require `--group-by author` and come with a banner.
2. The report always shows a **counter-metric** next to churn: throughput (lines that survived 90 days per week). Low churn with collapsing throughput is not an improvement.
3. Every report includes a "how to read this" section. Churn is a process signal. It rises naturally during greenfield and exploratory work, and pre-merge iteration is healthy.

---

## 9. Architecture

```
cli ──► repo_source (clone/fetch, GitHub API client)
          │
          ▼
     diff producers ×K (git diff-tree --stdin, parallel chunks)
          │  ordered merge
          ▼
     diff parser ──► provenance engine (sequential, checkpointed) ──► store (SQLite)
                                              ▲                  │
                       tagger (AI/team/phase) ┘                  ▼
                                                      metrics (SQL + pandas/polars)
                                                                 │
                                                      reporters (table/json/csv/html)
```

**Proposed stack:** Python 3.12, using the `git` CLI as a subprocess (no libgit2 dependency), polars for aggregation, SQLite for the store, Typer for the CLI, and a static HTML report with Vega-Lite. If profiling shows the provenance engine is the bottleneck, it can be ported to Rust later via PyO3 without changing the interface.

---

## 10. Testing / validation
- **Engine correctness:** on fixture repos and a sample of real OSS repos, at random commits, compare the engine's line origins with `git blame -w -M -C --first-parent`. Target ≥ 99.5% agreement.
- **Synthetic scenarios:** scripted repos for revert, rename+edit, squash vs merge workflow, a formatter commit, generated files, and censoring at the edge of history.
- **Benchmark:** a large OSS repo (e.g. `kubernetes/kubernetes`) for a full run, with time and memory recorded.
- **Sanity check against the literature:** pre-2022 OSS repos should land roughly in GitClear's 3–5% range at 14 days, as a rough check.

---

## 11. Milestones
| # | Scope |
|---|---|
| M1 | Provenance engine, filters, parallel diff producers, checkpoints/incremental runs, headline churn@W plus age bands, table/JSON output, local repos. Validated against blame. Benchmarked on the target repo, n8n and react. |
| M2 | Cohort tagging (model trailers, paths, phases), trends, `compare` with CIs, HTML report. |
| M3 | GitHub enrichment (merged_at, labels, pre-merge iteration), survival curves, hotspots, incremental cache. |
| M4 | Org mode (many repos), CI mode, optional token/AST-level diffing. |

---

## 12. Decisions (2026-11-27)
- Stack: Python.
- All code is treated as AI-written. Cohorts are by model, path, period and phase, not AI vs human.
- No squash merges: first-parent walk over linear history plus merge commits.
- Single repo for v1. The first target is a private, AI-built product repo ("the target repo").
- Performance is addressed by the design in §3.4.
- Deaths under 1 hour **stay in the headline**. The age bands are always shown next to it.
- **The window skips weekends and holidays.** The default is `10bd` (10 business days, about 2 calendar weeks, which keeps it comparable with GitClear's 14 days). Holidays come from the `holidays` package (`--holidays UA`, configurable country) plus a custom date list in `churn.yaml`. `--window 14d` still works for calendar time. In the prototype, skipping weekends moved results by ≤1.5 pp.
- Target repo generated files: no known extras beyond those in §3.3. The default source-code extension allowlist already excludes them.

## 13. Benchmarking (`churn bench`)
Published numbers use incompatible definitions (see [benchmarks.md](benchmarks.md)), so the tool ships its own reference set:
- `churn bench --refs refs.yaml` runs the exact same pipeline over a list of reference repos and prints the target repo alongside them.
- The reference list is grouped by landing workflow (squash/merge-PR vs direct commits) and by project age.
- Every report has a **comparable churn** line: churn excluding deaths under 24h. Squash-PR repos hide intra-PR churn, while direct-commit repos like the target repo expose it, so this line is the one to compare across repos. The all-bands headline is for tracking a repo against itself.
- First reference set: django, react, n8n, excalidraw, fastapi, activepieces, clawdbot.
