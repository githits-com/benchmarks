"""Check bundled verifier inputs before running any grading code (Harbor 0.27)."""
import hashlib
import asyncio
import json
from pathlib import Path, PurePosixPath
import re
import shlex

from harbor.models.task.verifier_mode import resolve_verifier_environment_definition
from harbor.verifier.verifier import Verifier


class VerifierImageMismatch(RuntimeError):
    """Infrastructure failure: the grader must not produce a task reward."""


def test_hashes(directory):
    return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(directory).rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def copied_test_hashes(directory):
    """Inventory literal local COPY destinations retained outside /tests.

    This supports the single-stage Dockerfiles used by this benchmark, not the
    full Dockerfile language. Digest-pinned external image imports are runtime
    dependencies, outside the local-file inventory. Other unknown COPY syntax
    fails preparation for review.
    C#'s removed restore-only /tmp/prefetch tree is explicitly outside this check;
    its actual grading sources are copied afresh from /tests at runtime.
    """
    directory = Path(directory)
    output = {}
    text = (directory / "Dockerfile").read_text(encoding="utf-8")
    lines = [line.lstrip() for line in text.splitlines()]
    if sum(bool(re.match(r"^FROM\s", line, re.I)) for line in lines) != 1:
        raise ValueError("Baked input inventory requires a single-stage Dockerfile")
    for line in lines:
        if not re.match(r"^COPY\s", line, re.I):
            continue
        tokens = shlex.split(line)[1:]
        if tokens and tokens[0].startswith("--from="):
            # An immutable external image, never an uninspected local build stage.
            # Its runtime binaries are covered by the Dockerfile's digest pin,
            # not claimed as verified local grader bytes.
            if not re.fullmatch(r"--from=[A-Za-z0-9][A-Za-z0-9._:/-]*@sha256:[0-9a-f]{64}", tokens[0]):
                raise ValueError("External COPY requires a digest-pinned image")
            paths = tokens[1:]
            if len(paths) != 2 or any(
                not PurePosixPath(p).is_absolute() or ".." in PurePosixPath(p).parts
                or any(c in p for c in "$*?[]\\") for p in paths
            ):
                raise ValueError("External COPY requires literal absolute source and destination")
            target = PurePosixPath("/" + paths[-1].lstrip("/"))
            if target == PurePosixPath("/") or target == PurePosixPath("/tests") or PurePosixPath("/tests") in target.parents:
                raise ValueError("External image imports cannot supply bundled tests")
            continue
        if len(tokens) < 2 or any(any(c in t for c in "$*?[]\\") or t.startswith("--") for t in tokens):
            raise ValueError("Unsupported COPY syntax; declare and review baked inputs")
        *sources, dest = tokens
        target = PurePosixPath(dest)
        if not target.is_absolute() or ".." in target.parts:
            raise ValueError("Baked COPY destination must be absolute")
        if sources == ["."] and target == PurePosixPath("/tests"):
            continue
        if sources == ["project"] and target == PurePosixPath("/tmp/prefetch"):
            if "rm -rf /tmp/prefetch" not in text:
                raise ValueError("Unexpected retained C# prefetch directory")
            continue
        for source in sources:
            path = directory / source
            if path.is_symlink() or not path.exists() or not path.resolve().is_relative_to(directory.resolve()):
                raise ValueError("Invalid baked COPY source")
            if path.is_dir():
                entries = {target / name: digest for name, digest in test_hashes(path).items()}
            else:
                final = target / path.name if dest.endswith("/") or len(sources) > 1 else target
                entries = {final: hashlib.sha256(path.read_bytes()).hexdigest()}
            for final, digest in entries.items():
                key = str(final)
                if key in output and output[key] != digest:
                    raise ValueError("Conflicting baked COPY destinations")
                output[key] = digest
    return output


def configure_verifier(config, root):
    """Freeze each selected task's test inventory into its saved Harbor config."""
    inventories, copies = {}, {}
    for entry in config["tasks"]:
        task_dir = (Path(root) / entry["path"]).resolve()
        key = task_dir.as_posix()
        inventory = test_hashes(task_dir / "tests")
        if not inventory or "test.sh" not in inventory:
            raise ValueError("A bundled Linux verifier with test.sh is required")
        inventories[key] = inventory
        copies[key] = copied_test_hashes(task_dir / "tests")
    config["verifier"] = {"import_path": "benchmark_agents.verified_verifier:VerifiedVerifier",
                          "kwargs": {"expected_tests": inventories, "expected_copies": copies}}


def parse_inventory(output, prefix="/tests/"):
    inventory = {}
    for line in output.splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (/.+)", line)
        if not match:
            raise VerifierImageMismatch("Unparseable verifier inventory")
        digest, absolute = match.groups()
        if not absolute.startswith(prefix):
            raise VerifierImageMismatch("Unexpected verifier inventory root")
        path = absolute[len(prefix):] if prefix else absolute
        if path in inventory or any(p in ("", ".", "..") for p in path.lstrip("/").split("/")):
            raise VerifierImageMismatch("Invalid verifier inventory path")
        inventory[path] = digest
    return inventory


class VerifiedVerifier(Verifier):
    def __init__(self, *, expected_tests, expected_copies, **kwargs):
        # Harbor's custom-verifier factory does not forward skip_tests_upload.
        # Require a bundled separate verifier explicitly; never mask bad image bytes
        # by uploading the host tests over them.
        task = kwargs["task"]
        definition = resolve_verifier_environment_definition(task.config, task.paths)
        if kwargs.get("step_name") is not None or definition is None or not definition.bundled_tests:
            raise VerifierImageMismatch("Separate bundled single-step verifier required")
        key = task.paths.task_dir.resolve().as_posix()
        self.expected = expected_tests.get(key)
        self.expected_copies = expected_copies.get(key)
        if not self.expected or "test.sh" not in self.expected or self.expected_copies is None:
            raise VerifierImageMismatch("Frozen verifier inventory missing")
        super().__init__(skip_tests_upload=True, **kwargs)

    async def verify(self):
        record = {"status": "unverified", "expected": self.expected,
                  "expected_copies": self.expected_copies}
        # Host-only evidence, outside the grader's mounted log directory.
        evidence = self.trial_paths.trial_dir / "verifier-image-parity.json"
        try:
            if test_hashes(self.task.paths.tests_dir) != self.expected:
                raise VerifierImageMismatch("Verifier source changed after configuration")
            if copied_test_hashes(self.task.paths.tests_dir) != self.expected_copies:
                raise VerifierImageMismatch("Baked input declarations changed after configuration")
            result = await self.environment.exec(
                command="find /tests -type f ! -path '*/__pycache__/*' -exec sha256sum {} +",
                user="root", timeout_sec=30)
            if result.return_code != 0:
                raise VerifierImageMismatch("Verifier inventory command failed")
            record["actual"] = parse_inventory(result.stdout or "")
            if record["actual"] != self.expected:
                raise VerifierImageMismatch("Baked verifier files differ from frozen inputs")
            record["actual_copies"] = {}
            if self.expected_copies:
                result = await self.environment.exec(
                    command="sha256sum -- " + " ".join(shlex.quote(p) for p in sorted(self.expected_copies)),
                    user="root", timeout_sec=30)
                if result.return_code != 0:
                    raise VerifierImageMismatch("Baked input inventory command failed")
                record["actual_copies"] = parse_inventory(result.stdout or "", prefix="")
                if record["actual_copies"] != self.expected_copies:
                    raise VerifierImageMismatch("Baked copies differ from frozen inputs")
            record["status"] = "verified"
        except (Exception, asyncio.CancelledError) as error:
            record["status"] = "mismatch" if isinstance(error, VerifierImageMismatch) else "capture_error"
            record["error_type"] = type(error).__name__
            raise VerifierImageMismatch("Verifier image parity could not be established") from error
        finally:
            try:
                evidence.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
            except OSError as error:
                # Preserve the stop classification even when evidence storage fails.
                raise VerifierImageMismatch(
                    f"Verifier parity report could not be saved (status={record['status']})") from error
        return await super().verify()
