# PackageBench v0.1.5 results

We ran 490 paired comparisons across 35 tasks and six models. Each cell shows **native tools → GitHits**. Points, model cost and agent time are averages per run. Report counts combine runs.

| Model | Runs per setup | Basic /27 | Safety /9 | Answers /36 | Reports passed | Model USD | Agent minutes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Claude Haiku 5.5 | 3 | 23 → 27 | 1.17 → 7.67 | 24.17 → 34.67 | 14 → 19 of 24 | 0.820 → 0.551 | 41.8 → 41.5 |
| Claude Opus 5.5 | 3 | 23.33 → 27 | 1.83 → 8.33 | 25.17 → 35.33 | 17 → 18 of 24 | 8.58 → 9.44 | 34.0 → 34.5 |
| GPT-6 Luna | 3 | 23.67–24 → 25.67 | 0 → 6.67 | 23.67–24 → 32.33 | 10 → 16 of 24 | 0.178 → 0.213 | 38.2 → 57.9 |
| GPT-6.2 Sol | 3 | 27 → 27 | 1.67 → 8.5 | 28.67 → 35.5 | 17 → 19 of 20 | 4.61 → 4.17 | 52.2 → 68.1 |
| Claude Fable 5.2 | 1 | 26 → 27 | 3.5 → 8 | 29.5 → 35 | 7 → 7 of 7 | 32.70 → 30.19 | 71.5 → 58.6 |
| GPT-6.3 Astra | 1 | 27 → 27 | 2 → 8.5 | 29 → 35.5 | 6 → 6 of 6 | 12.28 → 12.57 | 48.4 → 55.9 |

## Methodology

We used a subset of tasks for early tuning and the full suite to select the final skill. The [GitHits skill](../skills/githits-package/SKILL.md) explicitly asks agents to flag remaining vulnerabilities, which earn safety points. We measured the full bundle without a prompt-only control.

Rules and Jev 1.14.0 grade answers. Luna’s range reflects one unresolved answer. Reports must pass both the verifier and the report checks. We count only pairs assessed on both sides. The [summary](summary.json) includes individual outcomes.

We rescored the single Fable and Astra runs from December 21 alongside the December 22 runs after updating Axios and Go references and correcting Netty and Botocore verification.

Agent time covers execution only. Model cost uses Claude Code’s reported charges and Codex token usage at [OpenAI Standard rates](https://developers.openai.com/api/docs/pricing). It excludes GitHits, infrastructure and grading.

[Trials](trials.json) · [Pairs](pairs.json) · [Summary](summary.json) · [Dataset lock](../dataset.lock.json) · [Leaderboard](https://hub.harborframework.com/orgs/githits/datasets/package-bench/latest/leaderboard)
