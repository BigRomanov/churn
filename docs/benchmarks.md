# Benchmarks: where does the target repo stand?

Measured 2026-11-27 with `prototype/bench.py`. Each repo was measured the same way, so the numbers can be compared directly with each other. They **cannot** be compared directly with vendor numbers, which use other definitions (§2).

## 1. Our own measurements

**Method:**
- Walk the first-parent history, using rename tracking and `-w`.
- Count **source-code files only**, via an extension allowlist. Exclude vendor, dist, build, migrations, snapshots and generated files.
- Never count blank lines.
- Exclude bulk commits (more than 200 files or more than 5,000 lines).
- Right-censor: drop lines too young to have a full window.
- Churn = lines born that died within 14 calendar days ÷ lines born.

The 10-business-day variant (weekends skipped) came out within 1.5 pp of the 14-calendar-day number everywhere, and usually within 0.3 pp.

| Repo | Who writes it | How code lands | History | Lines born | **Churn@14d** | **Churn@14d, excluding deaths under 24h** | Share of churn under 24h |
|---|---|---|---|---|---|---|---|
| **target repo** (private) | AI agents (all) | direct commits | 2025-08 → 2026-11 | 686k | **12.5%** | **7.0%** | 44% |
| clawdbot | AI-heavy, young | mostly direct commits | 2025-11 → 2026-01 | 484k | 40.3% | 18.9% | 53% |
| django | human, mature | curated direct commits | 2005 → 2026 | 783k | 3.7% | 1.9% | 48% |
| n8n | human (pre-2025 clone) | squash PRs | 2019 → 2025-01 | 1.1M | 3.3% | 2.5% | 24% |
| react | human (pre-2025 clone) | squash PRs | 2013 → 2025-01 | 1.0M | 9.2% | 6.5% | 29% |
| excalidraw | human | squash PRs | 2020 → 2026 | 327k | 8.2% | 5.7% | 31% |
| activepieces | human (pre-2025 clone) | merge commits | 2022 → 2025-04 | 423k | 8.0% | 5.0% | 38% |
| fastapi | human | squash PRs | 2018 → 2026 | 112k | 7.9% | 4.5% | 43% |

### Project age dominates
A project's first year churns far more than its later years:

| Repo | First year | Mature years (median) |
|---|---|---|
| clawdbot | 48.6% (2025) | – |
| fastapi | 33.8% (2018) | ~2% |
| excalidraw | 25.1% (2020) | ~3.5% |
| activepieces | 22.0% (2022) | ~7% |
| react | 15.2% (2013) | ~7.5% |
| django | 8.2% (2005) | ~2% (since 2015) |
| **the target repo** | **12.5% over its first 16 months** | – |

Target repo by quarter:

| Quarter | Churn@14d | Excluding deaths under 24h | AI-trailer commits |
|---|---|---|---|
| 2025-Q3 | 18.9% | 11.7% | 4% |
| 2025-Q4 | 7.6% | 3.5% | 18% |
| 2026-Q1 | 3.7% | 2.8% | 35% |
| 2026-Q2 | 16.0% | 9.4% | 36% |
| 2026-Q3 | 19.1% | 11.3% | 50% |
| 2026-Q4 | 4.9% | 1.9% | 70% |

The AI-trailer column only shows how often commits carry a model trailer. All code is assumed to be AI-written regardless.

### Reading it
1. **The target repo is in good shape for a young project.** At 12.5% over its first 16 months, it sits below the first-year churn of every reference repo except django and n8n (n8n's public history starts at 1.3% in 2019, apparently after its early development), and well below clawdbot (the other AI-heavy, direct-commit repo, at 40%). Its 7.0% excluding deaths under 24h is in the same range as mature human-written react (6.5%) and excalidraw (5.7%).
2. **It is volatile.** Quarters swing between 3.7% and 19.1%. The high quarters (2025-Q3, 2026-Q2/Q3) should be inspected, using hotspots and the bulk/refactor breakdown in the real tool, before anyone draws conclusions.
3. **The share of churn under one hour is distinctive.** In the target repo, 28% of churn died within an hour overall, rising to 47% in 2026-Q4. Squash-PR repos sit at 0–12%, because their intra-PR fix-ups never reach main. That is an artefact of the workflow, not a quality difference. **For cross-repo comparison, use the "excluding deaths under 24h" column.** For tracking the target repo against itself, the headline (all bands) is fine.
4. **Mature, well-reviewed human repos sit around 2–7%.** Elite curated projects (django since 2015) sit at 1–2%.

### Caveats
- n = 8 repos. Four are existing local copies that were not updated: react and n8n stop in January 2025, activepieces in April 2025, and clawdbot in January 2026 (only about 2 months of history). django, fastapi and excalidraw were freshly cloned and are current.
- Line-level churn is noisy. One rewrite can move a quarter by several percentage points. The real tool will add bootstrap confidence intervals (spec §7).
- AI attribution via trailers is unreliable. clawdbot is known to be heavily AI-built but has trailers on only 1% of commits.
- Holidays were not modelled in the prototype, only weekends.

## 2. Published reference numbers (different definitions, use as rough bands)

| Source | Definition | Numbers |
|---|---|---|
| GitClear *AI Copilot Code Quality 2025*, p.7 / Appx A1 (via [Biggerstaff](https://www.mikebiggerstaff.me/writing/gitclear-40-percent)) | Lines reverted or updated within 2 weeks of authoring, as a % of changed lines. Commercial dataset, 211M lines. | 2020 3.1% · 2021 3.3% (pre-AI baseline) · 2022 3.3% · 2023 4.5% · 2024 5.7% |
| Secondhand reading of GitClear ([aidlc-kb](https://github.com/sratomun/aidlc-kb/blob/main/cases/GitClear-Study.md)) | % of *newly added* code revised within 2 weeks. Closest to our denominator. | 2020 5.5% → 2024 7.9% (unverified) |
| GitClear Jan 2026 / [GitKraken](https://www.gitkraken.com/reports/ai-multiplie=) | Same definition, per developer | Heavy AI users show about 9x the churn of non-users (unverified) |
| [LinearB 2026 Benchmarks](https://linearb.io/engineering-benchmarks/) | **Rework rate**: changes to code less than 21 days old, across about 6M PRs | Elite <3% · Good 3–5% · Fair 6–8% · Needs focus >8% |
| [Codeninety 2026](https://codeninety.com/downloads/developer-productivity-and-ai-tech-debt-2026.pdf) | 30-day churn | 8.4% → 14.1% with AI adoption (method not visible) |

**Placing the target repo on these scales:**
- On LinearB's tiers it would rate "Needs focus" on the headline (12.5%) and "Fair" on the measure excluding deaths under 24h (7.0%). But LinearB measures at PR granularity, which is closer to our 24h-excluded figure, and uses a longer window (21 days, which would push the target repo up).
- Against GitClear's industry averages (5–8%), the target repo is higher on the headline and in range on the 24h-excluded measure.

## 3. Proposed targets for the target repo

| Metric | Current (16 mo) | Target | Basis |
|---|---|---|---|
| Churn@10bd, excluding deaths under 24h, rolling quarter | 7.0% (range 1.9–11.7%) | **≤ 5%** | Between LinearB "good" and mature react/excalidraw |
| Churn@10bd, all bands | 12.5% | **≤ 8%** | GitClear 2024 AI-era average for new code |
| Quarter-to-quarter swing | 3.7–19.1% | Explain every quarter above 10% | Volatility check |
