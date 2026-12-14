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
from urllib.parse import urlsplit

from harbor.models.job.config import JobConfig
from benchmark_agents.claude_githits import FORBIDDEN_AUTH_ENV
from benchmark_agents.verified_verifier import configure_verifier
from profiles import FX_MODELS, MODELS, ROOT, agent_config, load_guidance
from stage_tasks import dataset_lock, default_tasks_dir, stage_task, task_directory, verify_task


def template(profile, arm):
    placeholder = "{{ instruction }}"
    body = (ROOT / "prompts/shared.md").read_text(encoding="utf-8").rstrip("\n") + "\n\n" + placeholder
    if arm == "vanilla":
        return body + "\n"
    directory, _ = load_guidance(profile)
    wrapper = (directory / "prompt.j2").read_bytes().decode("utf-8")
    if wrapper.count(placeholder) != 1:
        raise ValueError("Invalid prompt wrapper")
    return wrapper.replace(placeholder, body)


def make_config(profile, arm, task, output, task_name=None):
    name = (task_name or task.name) + "-" + arm
    config = {"job_name": name, "jobs_dir": str(output / "jobs"), "n_attempts": 1,
              "n_concurrent_trials": 1, "retry": {"max_retries": 0},
              "environment": {"type": "docker", "delete": True},
              "agents": [agent_config(profile, arm == "githits", output / (arm + ".j2"))],
              "tasks": [{"path": str(task)}]}
    if profile in FX_MODELS:
        config["agent_timeout_multiplier"] = 2.0
    configure_verifier(config, ROOT)
    JobConfig.model_validate(config)
    return config


def credentials(profile, treatment):
    env = dict(os.environ, PYTHONUTF8="1")
    if profile in FX_MODELS:
        env.pop("VERCEL_OIDC_TOKEN", None)
        env.pop("FX_BASE_URL", None)
        if profile == "fx-deepseek":
            env.pop("AI_GATEWAY_API_KEY", None)
            url = urlsplit(env.get("MODAL_DEEPSEEK_BASE_URL", ""))
            if (not env.get("MODAL_PROXY_TOKEN") or url.scheme != "https" or not url.hostname
                    or url.username is not None or url.query or url.fragment or not url.path.endswith("/v1")):
                raise ValueError("Set MODAL_PROXY_TOKEN and an HTTPS MODAL_DEEPSEEK_BASE_URL ending in /v1")
        else:
            env.pop("MODAL_PROXY_TOKEN", None)
            env.pop("MODAL_DEEPSEEK_BASE_URL", None)
            if not env.get("AI_GATEWAY_API_KEY"):
                raise ValueError("Set AI_GATEWAY_API_KEY for Ergo")
    elif profile == "codex":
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


def verify_skill_receipt(job_dir, profile, arm):
    receipts = list(job_dir.glob("*/agent/skill-surface.json"))
    if len(receipts) != 1:
        raise ValueError(f"Expected one skill verification record in {job_dir}")
    _, pins = load_guidance(profile)
    expected = {"profile": profile, "arm": arm, "githits_cli": None, "skill_files": {}}
    if arm == "githits":
        expected.update(githits_cli=pins["githits_cli"], skill_files=pins["skill_files"])
    if json.loads(receipts[0].read_bytes()) != expected:
        raise ValueError(f"Unexpected skill verification record in {job_dir}")


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=MODELS)
    parser.add_argument("--tasks-dir", type=Path)
    parser.add_argument("--task", action="append", help="Task name (repeatable). Defaults to the measured task set.")
    parser.add_argument("--seed", type=int, default=20261201)
    parser.add_argument("--output", type=Path, help="New run directory")
    parser.add_argument("--run", action="store_true", help="Run the prepared trials using Harbor")
    args = parser.parse_args()
    lock = dataset_lock("v1.0.3" if args.profile in FX_MODELS else "v1.0.2")
    tasks = lock["tasks"]
    names = sorted(tasks if args.task is None else set(args.task))
    # The measured Ergo run omitted this task. It remains selectable explicitly.
    if args.profile == "fx-ergo" and args.task is None:
        names.remove("supabase-postgrest-counted-pages")
    if set(names) - tasks.keys():
        parser.error("Unknown task name")
    directory = (args.tasks_dir or default_tasks_dir(lock["ref"])).resolve()
    sources = {name: task_directory(directory, name, tasks[name]) for name in names}
    rng = random.Random(args.seed)
    rng.shuffle(names)
    output = (args.output or ROOT / "runs" / (args.profile + "-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))).resolve()
    if output.is_relative_to(directory):
        parser.error("Choose an output directory outside the download")
    output.mkdir(parents=True, exist_ok=False)
    paths = {name: stage_task(source, output / "tasks" / source.name, tasks[name]["digest"])
             for name, source in sources.items()}
    for arm in ("vanilla", "githits"):
        (output / (arm + ".j2")).write_text(template(args.profile, arm), encoding="utf-8", newline="\n")
    schedule = []
    for name in names:
        arms = ["vanilla", "githits"]
        rng.shuffle(arms)
        for arm in arms:
            config = make_config(args.profile, arm, paths[name], output, task_name=name)
            path = output / (config["job_name"] + ".json")
            save(path, config)
            schedule.append({"task": name, "arm": arm, "config": path.name, "task_digest": tasks[name]["digest"],
                             "config_sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    save(output / "schedule.json", {"profile": args.profile, "dataset": lock["ref"],
                                    "seed": args.seed, "trials": schedule})
    print(f"Prepared {len(schedule)} trials in {output}", flush=True)
    if args.run:
        credentials(args.profile, True)
        for row in schedule:
            verify_task(paths[row["task"]], row["task_digest"])
            path = output / row["config"]
            if hashlib.sha256(path.read_bytes()).hexdigest() != row["config_sha256"]:
                raise ValueError("Prepared job configuration changed")
            arm = row["arm"]
            if (output / (arm + ".j2")).read_bytes() != template(args.profile, arm).encode("utf-8"):
                raise ValueError("Prepared prompt changed")
            subprocess.run([sys.executable, "-X", "utf8", "-m", "harbor.cli.main", "run",
                            "--config", str(path), "--yes"], cwd=ROOT, check=True,
                           env=credentials(args.profile, arm == "githits"))
            verify_skill_receipt(output / "jobs" / path.stem, args.profile, arm)


if __name__ == "__main__":
    main()
