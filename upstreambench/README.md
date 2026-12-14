# UpstreamBench

How effectively do coding agents find and use code across repositories? UpstreamBench compares the same agent with and without GitHits on 36 implementation tasks that use pinned open-source dependencies. Each language contributes six tasks: C#, Go, Java, Python, Rust, and TypeScript.

Both arms get the same task, environment, model, reasoning effort, and behavioral verifier. The vanilla arm has the harness's ordinary tools and network access. The GitHits arm also gets GitHits CLI 0.41.0, a harness-specific set of retrieval skills, and a prompt wrapper directing the agent to consult GitHits first for public dependencies. A passing verifier measures task completion. Understanding which retrieved code informed an edit requires inspecting the trial trace.

| Harness | Model | CLI version | GitHits guidance |
|---|---|---|---|
| Codex | `gpt-6.2-sol` | `0.171.0` | [Codex skills](skills/codex/) |
| Claude Code | `claude-opus-5-5` | `2.1.330` | [Claude skills](skills/claude/) |
| fx | `deepseek-ai/DeepSeek-V4.1-Flash-1017` | `0.0.18` | [DeepSeek skills](skills/fx-deepseek/) |
| fx | `amazon/ergo-1.0` | `0.0.18` | [Ergo skills](skills/fx-ergo/) |

[DeepSeek and Amazon Ergo results](results/fx-2026-12/) · [Codex and Claude Code results](results/)

### What each agent receives

Each harness uses two GitHits skills. Each skill has an instruction file and a reference file, for four pinned files per harness.

| Skill | Instruction | Reference |
|---|---|---|
| Code and docs | `githits-code/SKILL.md` | `githits-code/references/code-and-docs.md` |
| Packages | `githits-package/SKILL.md` | `githits-package/references/package.md` |

Both arms receive the [shared prompt](prompts/shared.md) and task instruction. The GitHits arm adds the wrapper from its skill directory. The manifests for [Codex](skills/codex/condition.json), [Claude](skills/claude/condition.json), [DeepSeek](skills/fx-deepseek/condition.json) and [Ergo](skills/fx-ergo/condition.json) pin the SHA-256 hashes of the wrapper and the four files.

Before the first model call, the runner installs the treatment skills into the harness's discovery directory, checks the exact file set and hashes in that directory, and checks the GitHits CLI version on the task user's PATH. Vanilla runs check for an empty skill directory and the absence of the GitHits CLI and token. Each successful check writes `agent/skill-surface.json` in the Harbor trial directory. This records the configuration the agent received. Its tool calls appear in the trial trace.

## Get the tasks

Run the commands for your chosen harness from `upstreambench/` with Python 3.12 or 3.13 and uv. Executing trials also requires Docker with Linux containers. The [Harbor dataset](https://hub.harborframework.com/datasets/githits/upstream-bench) contains the instructions, environments, verifiers and reference solutions. If access is restricted, sign in with a Harbor account that can access the dataset.

```sh
uv sync --locked
uv run harbor auth login
# Codex and Claude Code
uv run harbor download githits/upstream-bench@v1.0.2 --output-dir downloads
# fx with DeepSeek or Ergo
uv run harbor download githits/upstream-bench@v1.0.3 --output-dir downloads-fx
```

If you already have the task export, skip the Harbor login and download. For fx, place the folder containing `dataset.toml` and the 36 packages at `downloads-fx/upstream-bench/` or supply its path with `--tasks-dir`.

The [v1.0.2 lock](dataset.lock.json) and [v1.0.3 lock](results/fx-2026-12/dataset.lock.json) map each benchmark task name to its Harbor package and content digest. Use the benchmark name for `--task`, for example `graphql-request-isolation` for the `githits/upstreambench-graphql-request-isolation` package. The runner verifies the downloaded task bytes before each trial. To use an existing export, pass `--tasks-dir` pointing to the directory containing the 36 task folders.

### Building downloaded tasks with Docker

Harbor package exports can give every file the same modification time. When two tasks have different same-size files at the same relative path, Docker BuildKit's incremental context upload can reuse a previous file. The paired runner makes a per-run copy of each locked package, derives file timestamps from file contents, and verifies the copy's Harbor digest before building.

For other Harbor harnesses, use the same staging command before running a downloaded task locally:

```sh
uv run python stage_tasks.py --output docker-tasks --task graphql-request-isolation
uv run harbor run -p docker-tasks/upstreambench-graphql-request-isolation -a oracle
```

For fx, add `--version v1.0.3` to the staging command. Omit `--task` to stage the whole dataset. Use a new output directory for each export. A direct Harbor Hub run uses its own build environment. The local paired runner additionally checks the files baked into each verifier image before grading.

## Run a comparison

Set `GITHITS_TOKEN` for the GitHits arm. For Codex, set `CODEX_AUTH_JSON_PATH` to the native authentication file. For Claude Code, set `CLAUDE_CREDENTIALS_FILE` to the native OAuth credentials file and sign in with at least 45 minutes of credential validity remaining before each trial.

Choose a harness. Each command runs one vanilla trial and one GitHits trial on the same task. The harness selects its own skills automatically.

```sh
uv run python -X utf8 run.py codex --task graphql-request-isolation --run
uv run python -X utf8 run.py claude --task graphql-request-isolation --run
```

### Open models in fx

For DeepSeek set `MODAL_DEEPSEEK_BASE_URL` to your HTTPS OpenAI-compatible Modal Model API endpoint ending in `/v1` and `MODAL_PROXY_TOKEN` to its proxy token. For Ergo set `AI_GATEWAY_API_KEY` for Vercel AI Gateway. The runner pins Amazon Bedrock as the provider. Both profiles use high reasoning effort and twice the task’s default agent timeout.

Use dedicated, budget-limited credentials. The model endpoint credential is available inside the task sandbox. Keep local job files and traces private. Only the GitHits arm receives `GITHITS_TOKEN`.

Prepare a pair without credentials or paid inference. Add `--run` to execute it in Docker.

```sh
uv run python -X utf8 run.py fx-deepseek --task graphql-request-isolation
uv run python -X utf8 run.py fx-ergo --task graphql-request-isolation
```

Omit `--task` to prepare the measured task set. DeepSeek, Codex and Claude Code each use all 36 tasks. Ergo uses 35 by default. To try the omitted task, specify `--task supabase-postgrest-counted-pages`. Each invocation prepares one pair per task. For three attempts run the command three times with different `--seed` values. The recorded fx results used Daytona and Modal sandboxes. Local Docker timings and provider costs can differ.

### Run outputs

Omit `--run` to generate and validate the job configurations without starting agents or incurring model usage. The runner shuffles task and arm order with a recorded seed and executes trials serially. Each invocation gets a new directory under `runs/` with the schedule, prompt templates and configurations. Executed jobs also contain Harbor's individual results and verifier output.

For fx, read token counts from `usage` in each trial’s `agent/fx.json`. See the [fx pricing notes](results/fx-2026-12/#pricing). Keep raw trial files private. They can contain credentials, provider IDs and session transcripts.
