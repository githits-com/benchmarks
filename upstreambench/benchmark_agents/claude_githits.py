"""Native Claude Code adapters for the cross-language Claude comparison.

ClaudeCodePinned (baseline) installs exactly Claude Code 2.1.330 from npm, using the Node/npm
already present in the generic agent images (no apt or bootstrap script). It then enforces:
- subscription OAuth with no API-key, gateway or cloud-provider route;
- the exact main model and high effort;
- native web tools left enabled.
Its setup step, which runs before any model call, verifies that the fresh per-trial
CLAUDE_CONFIG_DIR exposes no skills and no GitHits CLI.

ClaudeWithGitHitsCLI (treatment) adds the same released npm GitHits CLI 0.41.0 install
as the Codex treatment. It
verifies that CLAUDE_CONFIG_DIR/skills holds exactly the four frozen code/package skill files
named by the frozen guidance condition.

Neither class:
- copies host settings, history, memory, plugins or skills;
- configures MCP;
- reads credentials. The OAuth token reaches the trial only through its environment.
"""

import json
import re
import shlex
from pathlib import Path

from pydantic import Field

from harbor.agents.installed.claude_code import ClaudeCode, ClaudeCodeOptions
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.utils.scripts import pinned_bin_wrapper_command

from benchmark_agents.skill_surface import register_and_verify

ROOT = Path(__file__).resolve().parents[1]
CLAUDE_CODE_VERSION = "2.1.330"
CLAUDE_CODE_PACKAGE = "@anthropic-ai/claude-code"
MODEL_ID = "claude-opus-5-5"
EFFORT = "high"
GITHITS_VERSION = "0.41.0"
CLI_SKILL_FILES = frozenset({
    "githits-code/SKILL.md", "githits-code/references/code-and-docs.md",
    "githits-package/SKILL.md", "githits-package/references/package.md",
})
# Routes that would bypass the subscription OAuth credential. Any non-empty value is refused.
FORBIDDEN_AUTH_ENV = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
    "AWS_BEARER_TOKEN_BEDROCK", "ANTHROPIC_VERTEX_PROJECT_ID",
)
NPM_ENV = 'export NPM_CONFIG_PREFIX="$HOME/.local"; export PATH="$HOME/.local/bin:$PATH"; '


def frozen_skill_files(guidance: str) -> dict[str, str]:
    """Relative path -> sha256 of the frozen CLI skill files named by a guidance condition."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", guidance or ""):
        raise ValueError("Guidance must name a frozen profile directory")
    pins = json.loads((ROOT / "skills" / guidance / "condition.json").read_text(encoding="utf-8"))
    files = dict(pins["skill_files"])
    if set(files) != CLI_SKILL_FILES:
        raise ValueError("Frozen guidance does not contain exactly the code and package skills")
    return files


class ClaudeCodePinned(ClaudeCode):
    """Baseline: native Claude Code 2.1.330, subscription OAuth only, no GitHits surface."""

    def _expected_skills(self) -> dict[str, str]:
        return {}

    def _check_settings(self) -> None:
        if self._version != CLAUDE_CODE_VERSION:
            raise ValueError(f"Claude Code version must be pinned to {CLAUDE_CODE_VERSION}")
        if self.options.reasoning_effort != EFFORT:
            raise ValueError("Claude comparison requires reasoning_effort=high")
        if self.options.fallback_model:
            raise ValueError("A fallback model is not allowed")
        if self.options.disable_web_search:
            raise ValueError("Native WebSearch/WebFetch must stay enabled in both arms")
        if self.mcp_servers:
            raise ValueError("No MCP server may be configured")
        if self.options.memory_dir or self.config_source is not None:
            raise ValueError("No host memory or settings may be uploaded")
        if self._resolved_model_name() != MODEL_ID:
            raise ValueError(f"Main model must resolve to exactly {MODEL_ID}")
        if bool(self.skills_dir) != bool(self._expected_skills()):
            raise ValueError("Skill exposure does not match the arm")

    async def _checked(self, environment, command, failure, env=None, user="agent") -> str:
        runner = self.exec_as_root if user == "root" else self.exec_as_agent
        try:
            result = await runner(environment, command=command, env=env)
        except Exception as error:  # _exec raises on non-zero exit; keep the failure explicit.
            raise RuntimeError(f"{failure}: {type(error).__name__}") from None
        if getattr(result, "return_code", 0) != 0:
            raise RuntimeError(failure)
        return result.stdout or ""

    def _write_record(self, name: str, record: dict) -> None:
        (self.logs_dir / name).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    async def _check_fresh_home(self, environment) -> None:
        state = await self._checked(environment, (
            'for p in "$HOME/.claude" "$HOME/.claude.json" "$HOME/.agents"; do '
            'if [ -e "$p" ]; then echo present; else echo absent; fi; done'
        ), "Cannot inspect agent home state")
        if state.split() != ["absent", "absent", "absent"]:
            raise RuntimeError("Agent home contains Claude/agent configuration or skills")

    async def install(self, environment: BaseEnvironment) -> None:
        self._check_settings()
        # Images already provide Node >= 22 and npm; fail instead of bootstrapping silently.
        await self._checked(environment, (
            "set -euo pipefail; command -v node >/dev/null; command -v npm >/dev/null; "
            "node -e 'process.exit(Number(process.versions.node.split(\".\")[0]) >= 22 ? 0 : 1)'"
        ), "Agent image lacks Node >= 22 / npm required by the pinned Claude Code package")
        version = await self._checked(environment, (
            "set -euo pipefail; " + NPM_ENV
            + "npm install --global --no-audit --no-fund --no-update-notifier "
            + shlex.quote(f"{CLAUDE_CODE_PACKAGE}@{CLAUDE_CODE_VERSION}") + " >/dev/null; "
            "claude --version"
        ), "Pinned Claude Code installation failed", env={"DISABLE_AUTOUPDATER": "1"})
        if self.parse_version(version) != CLAUDE_CODE_VERSION:
            raise RuntimeError(f"Installed Claude Code is not {CLAUDE_CODE_VERSION}")
        binary = await self._checked(environment, (
            "set -euo pipefail; " + NPM_ENV + 'sha256sum "$(readlink -f "$(command -v claude)")"'
        ), "Cannot hash the installed Claude Code binary")
        await self._check_fresh_home(environment)
        self._write_record("claude-install.json", {
            "claude_code_package": CLAUDE_CODE_PACKAGE, "claude_code_version": CLAUDE_CODE_VERSION,
            "installed_binary_sha256": (binary.split() or [None])[0],
            "node_npm_source": "agent image", "fresh_home_checked": True,
        })

    def _resolve_auth_env(self) -> dict[str, str]:
        if self.model_connection.provider != "anthropic":
            raise RuntimeError("Claude comparison requires the anthropic provider, not Bedrock or a gateway")
        if not self._should_force_oauth():
            raise RuntimeError("CLAUDE_FORCE_OAUTH must be set: subscription OAuth only")
        env = super()._resolve_auth_env()
        if not (env.get("CLAUDE_CODE_OAUTH_TOKEN") or "").strip():
            raise RuntimeError("CLAUDE_CODE_OAUTH_TOKEN is not available to the trial")
        offending = sorted(name for name in FORBIDDEN_AUTH_ENV
                           if (env.get(name) or self._extra_env.get(name) or "").strip())
        if offending:
            raise RuntimeError("Non-OAuth model route configured: " + ", ".join(offending))
        return env

    def _build_register_skills_command(self) -> str:
        return register_and_verify("claude", self.skills_dir, self._expected_skills(),
                                   self.environment_logs_dir)

    def _build_register_mcp_servers_command(self) -> str | None:
        if self.mcp_servers:
            raise ValueError("No MCP server may be configured")
        return None

    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        self._check_settings()
        await super().run(instruction, environment, context)


class ClaudeGitHitsOptions(ClaudeCodeOptions):
    frozen_guidance: str = Field(description="Frozen guidance profile whose CLI skills are exposed.")


class ClaudeWithGitHitsCLI(ClaudeCodePinned):
    """Treatment: the baseline plus the frozen GitHits CLI runtime and the two CLI skills."""

    options_model = ClaudeGitHitsOptions
    options: ClaudeGitHitsOptions

    def _expected_skills(self) -> dict[str, str]:
        if not hasattr(self, "_skill_pins"):
            self._skill_pins = frozen_skill_files(self.options.frozen_guidance)
        return self._skill_pins

    async def install(self, environment: BaseEnvironment) -> None:
        from profiles import load_guidance
        load_guidance(self.options.frozen_guidance)
        await super().install(environment)
        await self._checked(environment, (
            "set -euo pipefail; " + NPM_ENV
            + f"npm install --global --no-audit --no-fund githits@{GITHITS_VERSION} >/dev/null; "
            f'test "$(githits --version)" = "{GITHITS_VERSION}"'
        ), "Released GitHits CLI installation failed", env={"GITHITS_API_TOKEN": ""})
        located = (await self._checked(environment, (
            "set -euo pipefail; " + NPM_ENV + "command -v node; command -v githits"
        ), "Cannot locate node/githits")).strip().splitlines()
        if len(located) != 2:
            raise RuntimeError("Unexpected node/githits location output")
        await self._checked(environment, pinned_bin_wrapper_command(*located, "/usr/local/bin/githits"),
                            "Cannot install the githits PATH wrapper", user="root")
        startup = await self._checked(environment, "bash -lc 'githits --version'",
                                      "Released CLI startup failed", env={"GITHITS_API_TOKEN": ""})
        if startup.strip() != GITHITS_VERSION:
            raise RuntimeError("Released CLI failed Linux startup verification")
        await self._check_fresh_home(environment)
        self._write_record("released-cli.json", {
            "version": GITHITS_VERSION, "experimental": False, "source": "npm",
            "frozen_guidance": self.options.frozen_guidance,
        })
