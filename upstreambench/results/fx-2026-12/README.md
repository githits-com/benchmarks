# UpstreamBench v1.0.3 results

We ran DeepSeek V4.1 Flash and Amazon Ergo in fx 0.0.18 at high effort, with and without GitHits. The results include 426 trials and 193 eligible pairs. The table covers the 35 tasks both models attempted.

| Model | Vanilla passed | GitHits passed | Model cost savings | Agent time savings |
| --- | ---: | ---: | ---: | ---: |
| DeepSeek V4.1 Flash | 99/105 | 98/105 | 13.6% | 9.5% |
| Amazon Ergo | 102/105 | 103/105 | 18.7% | 14.7% |

## Methodology

We ran each task three times per setup. DeepSeek also attempted the PostgREST pagination task and failed all six trials. We excluded it from the Ergo run after unsuccessful trials with native tools. The trial records and summary include all 36 DeepSeek tasks.

For cost and time, we used pairs where both trials passed with complete measurements and matching task inputs. We averaged the eligible trials for each task and setup, then summed the 35 task averages. Savings are `100 × (1 − GitHits total / Vanilla total)`. Agent time covers agent execution. Model cost excludes infrastructure and GitHits charges.

## Pricing

We priced DeepSeek token usage at Modal’s list rates. For Ergo we used Vercel AI Gateway costs. One Ergo trial had no receipts available for verification. Its recorded cost matched the token counts.

[Trials](trials.json) · [Pairs](pairs.json) · [Summary](summary.json) · [Dataset lock](dataset.lock.json)

## Task fixes in v1.0.3

The [dataset lock](dataset.lock.json) pins 36 Harbor packages. Three changed since [v1.0.2](../../dataset.lock.json).

- **ClickHouse cohort report** fixes [issue #1](https://github.com/githits-com/benchmarks/issues/1). The test server now accepts multiple queries on one connection. A regression test forces connection reuse and checks the progress callbacks.
- **Marten tenant directory** installs PostgreSQL `16.15-0ubuntu0.24.04.1` from an Ubuntu snapshot in the verifier Dockerfile. The regular archive had dropped that build.
- **Meilisearch atomic reindex** clarifies that cancelling the context after the switch request starts does not end the wait for the switch.

The Codex and Claude Code results still reference the v1.0.2 packages used to grade them.

[Run a comparison](../../README.md#open-models-in-fx) · [Harbor dataset](https://hub.harborframework.com/orgs/githits/datasets/upstream-bench)
