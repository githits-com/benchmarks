"""Prepare or execute matched vanilla and GitHits trials."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time

from harbor.models.job.config import JobConfig
from benchmark_agents.claude_githits import FORBIDDEN_AUTH_ENV
from benchmark_agents.verified_verifier import configure_verifier
from profiles import harness, MODELS, ROOT, agent_config, load_guidance
from stage_tasks import dataset_lock, stage_task, task_directory, verify_task


def template(profile, arm):
    directory, _ = load_guidance(profile)
    path = ROOT / "prompts/baseline.j2" if arm == "vanilla" else directory / "prompt.j2"
    source = path.read_bytes().decode("utf-8")
    if source.count("{{ instruction }}") != 1 or (arm == "vanilla" and source.strip() != "{{ instruction }}"):
        raise ValueError("Invalid prompt")
    return source


def make_config(model, arm, task, output, task_name=None, environment="docker"):
    name = (task_name or task.name) + "-" + arm
    config = {"job_name": name, "jobs_dir": str(output / "jobs"), "n_attempts": 1,
              "n_concurrent_trials": 1, "retry": {"max_retries": 0},
              "environment": {"type": environment, "delete": True},
              "agents": [agent_config(model, arm == "githits", output / (arm + ".j2"))],
              "tasks": [{"path": str(task)}]}
    if environment == "modal":
        config["environment"]["kwargs"] = {"region": "us-east", "sandbox_timeout_secs": 10800}
    configure_verifier(config, ROOT)
    JobConfig.model_validate(config)
    return config


def credentials(profile, treatment):
    env = dict(os.environ, PYTHONUTF8="1")
    if profile == "codex":
        path = env.get("CODEX_AUTH_JSON_PATH")
        if not path or not Path(path).is_file():
            raise ValueError("Set CODEX_AUTH_JSON_PATH to a native Codex authentication file")
    else:
        if any(env.get(k) for k in FORBIDDEN_AUTH_ENV):
            raise ValueError("Claude runs require the native Anthropic OAuth route")
        path = env.get("CLAUDE_CREDENTIALS_FILE")
        if not path:
            raise ValueError("Set CLAUDE_CREDENTIALS_FILE to the native Claude credentials file")
        oauth = json.loads(Path(path).read_bytes())["claudeAiOauth"]
        if not oauth.get("accessToken") or oauth["expiresAt"] / 1000 < time.time() + 2700:
            raise ValueError("Refresh the Claude OAuth credential before launching")
        env["CLAUDE_CODE_OAUTH_TOKEN"] = oauth["accessToken"]
    if treatment:
        if not env.get("GITHITS_TOKEN"):
            raise ValueError("Set GITHITS_TOKEN for the GitHits arm")
    else:
        env.pop("GITHITS_TOKEN", None)
        env.pop("GITHITS_API_TOKEN", None)
    return env


def verified_trial(job_dir, profile, arm):
    results = list(job_dir.glob("*/result.json"))
    if len(results) != 1:
        raise ValueError(f"Expected one completed trial in {job_dir}")
    trial = results[0].parent
    receipt = trial / "agent/skill-surface.json"
    _, pins = load_guidance(profile)
    expected = {"profile": profile, "arm": arm, "githits_cli": None, "skill_files": {}}
    if arm == "githits":
        expected.update(githits_cli=pins["githits_cli"], skill_files=pins["skill_files"])
    if not receipt.is_file() or json.loads(receipt.read_bytes()) != expected:
        raise ValueError(f"Missing or unexpected skill verification record in {trial}")
    return trial


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("--tasks-dir", type=Path)
    parser.add_argument("--environment", choices=("docker", "modal"), default="docker")
    parser.add_argument("--task", action="append", help="Task name (repeatable). Defaults to the measured task set.")
    parser.add_argument("--seed", type=int, default=20261201)
    parser.add_argument("--output", type=Path, help="New run directory")
    parser.add_argument("--run", action="store_true", help="Run the prepared trials using Harbor")
    args = parser.parse_args()
    profile = harness(args.model)
    lock = dataset_lock()
    tasks = lock["tasks"]
    names = sorted(tasks if args.task is None else set(args.task))
    if set(names) - tasks.keys():
        parser.error("Unknown task name")
    directory = (args.tasks_dir or ROOT / "downloads/package-bench").resolve()
    sources = {name: task_directory(directory, name, tasks[name]) for name in names}
    rng = random.Random(args.seed)
    rng.shuffle(names)
    output = (args.output or ROOT / "runs" / (args.model + "-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))).resolve()
    if output.is_relative_to(directory):
        parser.error("Choose an output directory outside the download")
    output.mkdir(parents=True, exist_ok=False)
    paths = {name: stage_task(source, output / "tasks" / source.name, tasks[name]["digest"])
             for name, source in sources.items()}
    for arm in ("vanilla", "githits"):
        (output / (arm + ".j2")).write_text(template(profile, arm), encoding="utf-8", newline="\n")
    schedule = []
    for name in names:
        arms = ["vanilla", "githits"]
        rng.shuffle(arms)
        for arm in arms:
            config = make_config(args.model, arm, paths[name], output, task_name=name, environment=args.environment)
            path = output / (config["job_name"] + ".json")
            save(path, config)
            schedule.append({"task": name, "arm": arm, "config": path.name, "task_digest": tasks[name]["digest"],
                             "config_sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    save(output / "schedule.json", {"profile": profile, "model": MODELS[args.model], "dataset": lock["ref"],
                                    "environment": args.environment,
                                    "seed": args.seed, "trials": schedule})
    print(f"Prepared {len(schedule)} trials in {output}", flush=True)
    if args.run:
        credentials(profile, True)
        for row in schedule:
            verify_task(paths[row["task"]], row["task_digest"])
            path = output / row["config"]
            if hashlib.sha256(path.read_bytes()).hexdigest() != row["config_sha256"]:
                raise ValueError("Prepared job configuration changed")
            arm = row["arm"]
            if (output / (arm + ".j2")).read_bytes() != template(profile, arm).encode("utf-8"):
                raise ValueError("Prepared prompt changed")
            subprocess.run([sys.executable, "-X", "utf8", "-m", "harbor.cli.main", "run",
                            "--config", str(path), "--yes"], cwd=ROOT, check=True,
                           env=credentials(profile, arm == "githits"))
            verified_trial(output / "jobs" / path.stem, profile, arm)


if __name__ == "__main__":
    main()
