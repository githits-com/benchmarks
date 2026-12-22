"""Native Codex adapters with a verified per-arm GitHits CLI and skill surface."""

from harbor.agents.installed.codex import Codex
from harbor.environments.base import BaseEnvironment

from benchmark_agents.githits_cli import install_githits_cli
from benchmark_agents.skill_surface import register_and_verify


class CodexPinned(Codex):
    def _expected_skills(self):
        return {}

    def _build_register_skills_command(self) -> str:
        return register_and_verify("codex", self.skills_dir, self._expected_skills(),
                                   self.environment_logs_dir)


class CodexWithGitHitsCLI(CodexPinned):
    def _expected_skills(self):
        from profiles import load_guidance

        return load_guidance("codex")[1]["skill_files"]

    async def install(self, environment: BaseEnvironment) -> None:
        await super().install(environment)
        await install_githits_cli(self, environment)
