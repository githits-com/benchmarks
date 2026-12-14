"""Native fx with the measured inference routes and pinned GitHits skills."""

from harbor.agents.installed.fx import Fx
from harbor.environments.base import BaseEnvironment

from benchmark_agents.githits_cli import install_githits_cli
from benchmark_agents.skill_surface import register_and_verify

MODELS = {
    "fx-deepseek": "openai/deepseek-ai/DeepSeek-V4.1-Flash-1017",
    "fx-ergo": "vercel_ai_gateway/amazon/ergo-1.0",
}


class FxPinned(Fx):
    def _build_settings(self):
        settings = super()._build_settings()
        settings.update(session_titles=False, fast_mode=False, ultrafast_mode=False)
        if self.model_name == MODELS["fx-ergo"]:
            settings.update(provider_order=["bedrock"], provider_strict=True)
        return settings

    def _expected_skills(self, profile):
        return {}

    def _build_register_skills_command(self) -> str:
        profile = next(key for key, model in MODELS.items() if self.model_name == model)
        return register_and_verify(profile, self.skills_dir, self._expected_skills(profile),
                                   self.environment_logs_dir)


class FxWithGitHitsCLI(FxPinned):
    def _expected_skills(self, profile):
        from profiles import load_guidance

        return load_guidance(profile)[1]["skill_files"]

    async def install(self, environment: BaseEnvironment) -> None:
        await super().install(environment)
        await install_githits_cli(self, environment)
