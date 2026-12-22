# PackageBench

How well do coding agents choose, upgrade and review dependencies? PackageBench compares native tools with GitHits on 35 tasks across nine languages.

Both setups use the same task, model, harness, high reasoning effort and native web access. The native agent gets the [task instruction](prompts/baseline.j2). GitHits adds CLI 0.47.0, a [prompt prefix](skills/prompt.j2) and the [package](skills/githits-package/SKILL.md) and [code](skills/githits-code/SKILL.md) skills. The runner checks the [pinned files](skills/condition.json) and records each setup in `agent/skill-surface.json`.

| Harness | CLI version | Model arguments |
| --- | --- | --- |
| Claude Code | 2.1.330 | `haiku`, `opus`, `fable` |
| Codex | 0.177.4 | `luna`, `sol`, `astra` |

[Results](results/) · [Harbor dataset](https://hub.harborframework.com/orgs/githits/datasets/package-bench) · [Leaderboard](https://hub.harborframework.com/orgs/githits/datasets/package-bench/latest/leaderboard) · [Dataset lock](dataset.lock.json)

## Get the tasks

Run these commands from `packagebench/` with Python 3.12 or 3.13 and uv. Local execution requires Docker with Linux containers.

```sh
uv sync --frozen
uv run harbor auth login
uv run harbor download githits/package-bench@v0.1.5 --output-dir downloads
uv run python downloads/package-bench/score.py
```

The runner verifies the task digests and stages files for Docker. For other Harbor agents, run `uv run python stage_tasks.py --output runs/staged` first and use the staged tasks.

## Run a comparison

Set `GITHITS_TOKEN` and the credential path for your harness.

- Claude Code uses `CLAUDE_CREDENTIALS_FILE` with native OAuth. Each trial requires at least 45 minutes of remaining validity. Remove API-key and gateway overrides.
- Codex uses `CODEX_AUTH_JSON_PATH` with native authentication.

Run one task with both setups. Omit `--run` to prepare a plan without model charges. Omit `--task` to run all 35 pairs.

```sh
uv run python run.py haiku --task botocore-runtime-advisory-review --seed 41 --output runs/pair-01 --run
```

The runner executes trials sequentially in Docker. To use Modal US East, as in the recorded runs, configure Modal and use `uv run --extra modal python run.py haiku --environment modal` with the same options.

Use a new directory and seed for each repetition. Interrupted runs cannot resume. Keep completed pairs and rerun both sides of any interrupted task in a new directory. Keep credentials and raw traces private.

## Score a run

**Use the answer scorer.** On 16 read-only tasks, Harbor’s verifier checks only that inputs stayed unchanged. We score 27 answers for up to 27 basic points and nine safety points. Eight structured reports are graded separately.

```sh
uv run python score_run.py runs/pair-01 > runs/pair-01/scores.json
```

The paired scorer requires a complete schedule. For a single job, use `uv run python downloads/package-bench/score.py <job-directory>`. Offline grading leaves ambiguous answers unresolved. See the downloaded `GUIDE.md` before using `--jev`, which sends masked answers and references to Typesafe and may incur charges.

Recompute the recorded tables offline with `python results/verify.py`. View the leaderboard with `uv run harbor hub leaderboard show githits/package-bench/december-2026`.
