# UpstreamBench v1.0.2 results

For each of 36 tasks, Codex and Claude Code each have three selected paired measurements with and without GitHits. The results include 216 pairs and 432 trials.

| Harness | Vanilla passed | GitHits passed | Model cost savings | Agent time savings |
| --- | ---: | ---: | ---: | ---: |
| Codex | 108/108 | 108/108 | 13.9% | 5.5% |
| Claude Code | 108/108 | 108/108 | 12.5% | 15.0% |

## Methodology

For each harness, average the three measurements for each task and arm, then sum the 36 task averages for each arm. Savings are `100 × (1 − GitHits total / Vanilla total)`. The calculation uses passing pairs with complete metrics and matching task inputs. Agent time is elapsed time during agent execution. Model cost is in USD and excludes infrastructure and GitHits charges. Codex cost is reconstructed from logged token usage. Claude Code cost comes from the final native result.

[Trials](trials.json) · [Pairs](pairs.json) · [Summary](summary.json) · [Dataset lock](../dataset.lock.json)
