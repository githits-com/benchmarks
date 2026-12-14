"""Pinned Harbor harness configurations for UpstreamBench."""
import hashlib
import json
from pathlib import Path

from benchmark_agents.claude_githits import CLI_SKILL_FILES
from benchmark_agents.fx_githits import MODELS as FX_MODELS

ROOT = Path(__file__).resolve().parent
MODELS = {"codex": "gpt-6.2-sol", "claude": "anthropic/claude-opus-5-5", **FX_MODELS}
VERSIONS = {"codex": "0.171.0", "claude": "2.1.330", **dict.fromkeys(FX_MODELS, "0.0.18")}
GITHITS_ENV = {
    "GITHITS_API_TOKEN": "${GITHITS_TOKEN}",
    "GITHITS_DISABLE_UPDATE_CHECK": "1",
    "GITHITS_DISABLE_SKILL_UPDATE": "1",
}


def load_guidance(profile):
    if profile not in MODELS:
        raise ValueError(f"Unknown harness {profile}")
    directory = ROOT / "skills" / profile
    pins = json.loads((directory / "condition.json").read_bytes())
    files = pins["skill_files"]
    if set(files) != CLI_SKILL_FILES or pins["githits_cli"] != "0.41.0":
        raise ValueError("Invalid skill manifest")
    actual = {p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file()}
    if actual != set(files) | {"prompt.j2", "condition.json"}:
        raise ValueError("Unexpected skill bundle contents")
    for path, digest in {**files, "prompt.j2": pins["prompt_sha256"]}.items():
        if hashlib.sha256((directory / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Checksum mismatch for {profile}/{path}")
    return directory, pins


def agent_config(profile, treatment, template):
    options = {"version": VERSIONS[profile], "reasoning_effort": "high",
               "prompt_template_path": str(template)}
    agent = {"model_name": MODELS[profile], "kwargs": options}
    if profile in FX_MODELS:
        adapter = "FxWithGitHitsCLI" if treatment else "FxPinned"
        agent["import_path"] = "benchmark_agents.fx_githits:" + adapter
        if profile == "fx-deepseek":
            agent["env"] = {"AI_GATEWAY_API_KEY": "${MODAL_PROXY_TOKEN}",
                            "FX_BASE_URL": "${MODAL_DEEPSEEK_BASE_URL}"}
        else:
            agent["env"] = {"AI_GATEWAY_API_KEY": "${AI_GATEWAY_API_KEY}"}
    elif profile == "claude":
        adapter = "ClaudeWithGitHitsCLI" if treatment else "ClaudeCodePinned"
        agent["import_path"] = "benchmark_agents.claude_githits:" + adapter
        agent["env"] = {"CLAUDE_FORCE_OAUTH": "1", "CLAUDE_CODE_OAUTH_TOKEN": "${CLAUDE_CODE_OAUTH_TOKEN}",
                        "DISABLE_AUTOUPDATER": "1"}
        options["disable_web_search"] = False
        if treatment:
            options["frozen_guidance"] = profile
    else:
        options["web_search"] = "live"
        options["config"] = {"features": {"apps": False, "plugins": False, "memories": False}}
        if treatment:
            agent["import_path"] = "benchmark_agents.codex_githits_cli:CodexWithGitHitsCLI"
        else:
            agent["import_path"] = "benchmark_agents.codex_githits_cli:CodexPinned"
    if treatment:
        directory, _ = load_guidance(profile)
        agent.setdefault("env", {}).update(GITHITS_ENV)
        agent["skills"] = [str(directory / s) for s in ("githits-code", "githits-package")]
    return agent
