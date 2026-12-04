"""Install the released GitHits CLI on the task user's PATH."""

import shlex

from harbor.agents.installed.base import BaseInstalledAgent
from harbor.environments.base import BaseEnvironment
from harbor.utils.scripts import pinned_bin_wrapper_command

GITHITS_VERSION = "0.41.0"
NPM_ENV = (
    "set -euo pipefail; "
    'if [ -s "$HOME/.nvm/nvm.sh" ]; then . "$HOME/.nvm/nvm.sh"; fi; '
    'export NPM_CONFIG_PREFIX="$HOME/.local"; export PATH="$HOME/.local/bin:$PATH"; '
)


async def install_githits_cli(agent: BaseInstalledAgent, environment: BaseEnvironment) -> None:
    await agent.exec_as_agent(
        environment,
        command=NPM_ENV + f"npm install --global --no-audit --no-fund githits@{GITHITS_VERSION}; "
        + f'test "$(githits --version)" = "{GITHITS_VERSION}"',
        env={"GITHITS_API_TOKEN": ""},
    )
    binaries = await agent.exec_as_agent(environment, command=NPM_ENV + "command -v node; command -v githits")
    node, githits = binaries.stdout.strip().splitlines()
    # Login shells can reset PATH, so pin the paths to both executables.
    await agent.exec_as_root(
        environment,
        command=pinned_bin_wrapper_command(node, githits, "/usr/local/bin/githits"),
    )
    await agent.exec_as_agent(
        environment,
        command="bash -lc " + shlex.quote(f'test "$(githits --version)" = "{GITHITS_VERSION}"'),
        env={"GITHITS_API_TOKEN": ""},
    )
