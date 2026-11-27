# Research notes: code churn as a process-quality signal

Collected 2026-11-27. "Verified" means I read the primary source or a close summary of it. "Secondhand" means I only saw it quoted elsewhere.

## 1. Foundational work (pre-AI)

| Source | Finding | Relevance |
|---|---|---|
| Nagappan & Ball, *Use of Relative Code Churn Measures to Predict System Defect Density*, ICSE 2005 ([paper](https://www.st.cs.uni-saarland.de/edu/recommendation-systems/papers/ICSE05Churn.pdf)) | **Absolute** churn predicts defect density poorly. **Relative** churn (normalised by size, by time span, by number of files) predicts it well: it separated fault-prone from non-fault-prone Windows Server 2003 binaries with 89% accuracy. *Verified.* | Our headline numbers must be ratios (churned lines / added lines) and never raw counts. Raw counts just reward doing less. |
| Śliwerski, Zimmermann & Zeller, *When do changes induce fixes?* (SZZ), MSR 2005 | Finds the commits that introduced bugs by blaming the lines that later fix commits changed. *From memory, the standard technique.* | This is the same machinery we need: line-level provenance, then linking a later change back to the change that created the line. |
| Hassan, *Predicting faults using the complexity of code changes*, ICSE 2009 | Scattered, high-entropy change patterns predict faults. *From memory.* | Possible later metric: how spread out the churn is. |

## 2. AI-era industry research

| Source | Finding | Caveats |
|---|---|---|
| GitClear, *Coding on Copilot* (Jan 2024) and *AI Copilot Code Quality 2025* ([summary](https://arc.dev/talent-blog/impact-of-ai-on-code/), [2025 report](https://www.gitclear.com/ai_assistant_code_quality_2025_research)) | Defines churn as **code that is reverted or significantly altered within two weeks of being written**. This is where our 14-day default comes from. Churn was 3–4% of code in 2020–2022, 5.5% in 2023, and projected above 7% for 2024. Copied/pasted lines overtook moved lines for the first time in 2024. GitClear sorts every change into one of seven operations: add, delete, move, update, find/replace, copy/paste, no-op. | GitClear sells this kind of analytics. The data is correlational and comes from 211M changed lines across its customers. |
| GitClear Jan 2026 / GitKraken *AI Multiplier Effect* ([report](https://www.gitkraken.com/reports/ai-multiplie=)) | Heavy AI users show about 9x more churn than non-users (2,172 developer-weeks, Sep–Dec 2025). | *Secondhand.* The heaviest AI users are probably also the most prolific committers. Selection effects are likely. |
| DORA 2024+: **Rework rate** ([history](https://dora.dev/guides/dora-metrics/history/), [CDF](https://cd.foundation/blog/2025/10/16/dora-5-metrics/)) | A fifth DORA metric: the share of deployments that are unplanned and fix earlier work. | Measured per deployment, not per line. It sits alongside our metric rather than duplicating it. Thoughtworks warns that pipeline data alone doesn't capture stability. |
| Jellyfish 2026 | Reverted code rose 5–11% under high AI adoption. | *Secondhand* via a blog. |

## 3. AI-era academic research

| Source | Finding | Caveats |
|---|---|---|
| *Not All Agents Are Equal: Code Quality and Post-Merge Maintenance Across Five Autonomous Coding Agents* ([arXiv 2609.17598](https://arxiv.org/abs/2609.17598)) | 37,623 PRs across 2,807 repos (Dec 2024–Jul 2025). Revert rates: Codex 6.1%, human baseline 11.5%, Devin 14.5%. The other agents were statistically indistinguishable from humans. Claude Code had the lowest churn per changed line. *Abstract verified.* | Public GitHub repos only. Agents and humans may be working on different tasks. |
| *When AI Code Doesn't Stick: Reverted Changes Introduced by AI Coding Agents* ([ACM](https://dl.acm.org/doi/10.1145/3793302.3793587)) | Human PRs were reverted at 4.68%, AI agents overall at 2.66%, Copilot at 7.57%. | *Secondhand* (the page returned 403). Agents get smaller, safer tasks, which lowers their revert rate. |
| REP_CHURN / CodeDelta ([paper](https://codedelta.app/paper-repchurn.html)) | Splits churn into **rework** (lines edited in place) and **replacement** (lines deleted or inserted). Hand-maintained projects sit near 17% rework. An AI-built app sat near 0.2%, because AI tends to regenerate code rather than repair it. | Self-published by the tool's vendor, with n=9 and the key AI data point from one private repo. Treat it as a hypothesis, but the rework/replacement split is cheap to add. |

## 4. What this means for the tool

1. **Validated parameters.** The 14-day window comes from GitClear. Ratio metrics come from Nagappan & Ball. Line-level provenance comes from SZZ.
2. **AI studies disagree in sign.** Depending on vendor, agent and task mix, AI comes out at anywhere from roughly 0.5x to 9x the human rate. Population studies can't tell you about *your* process. Measuring your own repo over time and comparing cohorts is the more useful question, and that is the gap this tool fills.
3. **Confounders we must control for.** These are task size, author productivity, project phase (greenfield work churns more; the REP_CHURN paper saw this in pre-AI hypergrowth), refactors, and generated code.
4. **Lower churn is not always better.** If people learn their churn is being watched, they can lower it by not fixing things. The metric needs to sit next to a counter-metric and has to be clearly framed as a team process signal, never a ranking of individuals.
