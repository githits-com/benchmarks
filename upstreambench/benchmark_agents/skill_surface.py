"""Check the skills and CLI the agent can discover immediately before startup."""

import json
import shlex

from benchmark_agents.githits_cli import GITHITS_VERSION


def register_and_verify(profile, source, expected, logs_dir):
    """Build the final registration step for Harbor's native agent setup command."""
    if bool(source) != bool(expected):
        raise ValueError(f"{profile} skill upload does not match the requested arm")

    if profile == "claude":
        root = '"${CLAUDE_CONFIG_DIR:?}/skills"'
        other_roots = '"$HOME/.claude/skills" "$PWD/.claude/skills"'
    elif profile in ("fx-deepseek", "fx-ergo"):
        root = '"${HOME:?}/.fx/skills"'
        other_roots = '"$PWD/.fx/skills" "$HOME/.agents/skills" "$PWD/.agents/skills"'
    elif profile == "codex":
        root = '"${HOME:?}/.agents/skills"'
        other_roots = ('"${CODEX_HOME:?}/skills" "$PWD/.agents/skills" '
                       '"$HOME/.codex/skills" "/etc/codex/skills"')
    else:
        raise ValueError(f"Unknown harness {profile}")

    checks = [
        f"skill_root={root}",
        'test ! -L "$skill_root"',
        # Refuse another discoverable copy which could shadow the checked files.
        f'for other in {other_roots}; do '
        'if [ "$other" != "$skill_root" ]; then '
        'for skill in githits-code githits-package; do '
        'test ! -e "$other/$skill" && test ! -L "$other/$skill" || exit 1; done; fi; done',
    ]
    if expected:
        listing = "\n".join(f"{digest}  {path}" for path, digest in sorted(expected.items()))
        checks.extend([
            'mkdir -p "$skill_root"',
            f'cp -R -- {shlex.quote(source.rstrip("/") + "/.")} "$skill_root/"',
            'cd -- "$skill_root"',
            'unexpected="$(find . ! -type d ! -type f -print -quit)" && test -z "$unexpected"',
            f'count="$(find . -type f | wc -l)" && test "$count" -eq {len(expected)}',
            f'printf "%s\\n" {shlex.quote(listing)} | sha256sum --check --quiet -',
            f'test "$(githits --version)" = {shlex.quote(GITHITS_VERSION)}',
        ])
    else:
        checks.extend([
            '{ test ! -e "$skill_root" || '
            '{ test -d "$skill_root" && entry="$(find "$skill_root" -mindepth 1 -print -quit)" && test -z "$entry"; }; }',
            '! command -v githits >/dev/null 2>&1',
            'test -z "${GITHITS_API_TOKEN:-}${GITHITS_TOKEN:-}"',
        ])
    if profile == "claude":
        checks.append('test ! -e "$CLAUDE_CONFIG_DIR/.claude.json"')

    record = {"profile": profile, "arm": "githits" if expected else "vanilla",
              "githits_cli": GITHITS_VERSION if expected else None, "skill_files": expected}
    receipt = shlex.quote((logs_dir / "skill-surface.json").as_posix())
    checks.append(f'printf "%s\\n" {shlex.quote(json.dumps(record, sort_keys=True))} > {receipt}')
    return "(\n" + " &&\n".join(checks) + "\n) || { echo 'GitHits skill or CLI verification failed' >&2; exit 1; }"
