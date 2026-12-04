# UpstreamBench

How effectively do coding agents find and use code across repositories? UpstreamBench compares the same agent with and without GitHits on 36 implementation tasks that use pinned open-source dependencies. Each language contributes six tasks: C#, Go, Java, Python, Rust, and TypeScript.

Both arms get the same task, environment, model, reasoning effort, and behavioral verifier. The vanilla arm has the harness's ordinary tools and network access. The GitHits arm also gets GitHits CLI 0.41.0, a harness-specific set of retrieval skills, and a prompt wrapper directing the agent to consult GitHits first for public dependencies. A passing verifier measures task completion. Understanding which retrieved code informed an edit requires inspecting the trial trace.

| Harness | Model | CLI version | GitHits guidance |
|---|---|---|---|
| Codex | `gpt-6.2-sol` | `0.171.0` | [Codex skills](skills/codex/) |
| Claude Code | `claude-opus-5-5` | `2.1.330` | [Claude skills](skills/claude/) |

### What each agent receives

Each harness uses two GitHits skills. Each skill has an instruction file and a reference file, for four pinned files per harness.

| Skill | Instruction | Reference |
|---|---|---|
| Code and docs | `githits-code/SKILL.md` | `githits-code/references/code-and-docs.md` |
| Packages | `githits-package/SKILL.md` | `githits-package/references/package.md` |

Both arms receive the [shared prompt](prompts/shared.md) and task instruction. The GitHits arm adds the wrapper from its skill directory. The [Codex manifest](skills/codex/condition.json) and [Claude manifest](skills/claude/condition.json) pin the SHA-256 hashes of the wrapper and the four files.

Before the first model call, the runner installs the treatment skills into the harness's discovery directory, checks the exact file set and hashes in that directory, and checks the GitHits CLI version on the task user's PATH. Vanilla runs check for an empty skill directory and the absence of the GitHits CLI and token. Each successful check writes `agent/skill-surface.json` in the Harbor trial directory. This records the configuration the agent received. Its tool calls appear in the trial trace.

## Get the tasks

Run the following from the `upstreambench/` directory with Python 3.12 or 3.13, uv, and Docker with Linux containers. The [Harbor dataset](https://hub.harborframework.com/datasets/githits/upstream-bench) contains the instructions, environments, verifiers and reference solutions. If access is restricted, sign in with a Harbor account that can access the dataset.

```sh
uv sync --locked
uv run harbor auth login
uv run harbor download githits/upstream-bench@v1.0.2 --output-dir downloads
```

The [task lock](dataset.lock.json) maps each benchmark task name to its Harbor package and content digest. Use the benchmark name for `--task`, for example `graphql-request-isolation` for the `githits/upstreambench-graphql-request-isolation` package. The runner verifies the downloaded task bytes before each trial. To use an existing export, pass `--tasks-dir` pointing to the directory containing the 36 task folders.

### Building downloaded tasks with Docker

Harbor package exports can give every file the same modification time. When two tasks have different same-size files at the same relative path, Docker BuildKit's incremental context upload can reuse a previous file. The paired runner makes a per-run copy of each locked package, derives file timestamps from file contents, and verifies the copy's Harbor digest before building.

For other Harbor harnesses, use the same staging command before running a downloaded task locally:

```sh
uv run python stage_tasks.py --output docker-tasks --task graphql-request-isolation
uv run harbor run -p docker-tasks/upstreambench-graphql-request-isolation -a oracle
```

Omit `--task` to stage the whole dataset. Use a new output directory for each export. A direct Harbor Hub run uses its own build environment. The local paired runner additionally checks the files baked into each verifier image before grading.

## Run a comparison

Set `GITHITS_TOKEN` for the GitHits arm. For Codex, set `CODEX_AUTH_JSON_PATH` to the native authentication file. For Claude Code, set `CLAUDE_CREDENTIALS_FILE` to the native OAuth credentials file and sign in with at least 45 minutes of credential validity remaining before each trial.

Choose a harness. Each command runs one vanilla trial and one GitHits trial on the same task. The harness selects its own skills automatically.

```sh
uv run python -X utf8 run.py codex --task graphql-request-isolation --run
uv run python -X utf8 run.py claude --task graphql-request-isolation --run
```

Omit `--task` to evaluate all 36 tasks with that harness. Omit `--run` to generate and validate the job configurations without starting agents or incurring model usage. The runner shuffles task and arm order with a recorded seed and executes trials serially. Each invocation gets a new directory under `runs/` with the schedule, prompt templates and configurations. Executed jobs also contain Harbor's individual results and verifier output.

[Three-run results and scoring](results/README.md)
