"""Materialize locked Harbor tasks with file timestamps derived from their contents."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from harbor.publisher.packager import Packager

ROOT = Path(__file__).resolve().parent


def default_tasks_dir(version):
    return ROOT / ("downloads-fx" if version == "v1.0.3" else "downloads") / "upstream-bench"


def dataset_lock(version):
    if version == "v1.0.2":
        path = ROOT / "dataset.lock.json"
    elif version == "v1.0.3":
        path = ROOT / "results/fx-2026-12/dataset.lock.json"
    else:
        raise ValueError(f"Unknown dataset version {version}")
    lock = json.loads(path.read_bytes())
    if lock["ref"] != version:
        raise ValueError(f"Unexpected dataset version in {path}")
    return lock


def task_directory(directory, name, entry):
    package = entry.get("package", f"githits/{name}")
    match = re.fullmatch(r"[a-z0-9-]+/([a-z0-9-]+)", package)
    if not match:
        raise ValueError(f"Invalid Harbor task package for {name}")
    return directory / match.group(1)


def verify_task(path, digest):
    if not (path / "task.toml").is_file():
        raise ValueError(f"Missing {path}. Download the dataset as described in README.md.")
    actual, files = Packager.compute_content_hash(path)
    if "sha256:" + actual != digest:
        raise ValueError(f"Task digest mismatch for {path.name}")
    return files


def stage_task(source, destination, digest):
    """Copy package files, distinguish their BuildKit metadata, and recheck the package."""
    source = source.resolve()
    destination = destination.resolve()
    if destination.is_relative_to(source):
        raise ValueError("The staging directory must be outside the downloaded task")
    if destination.exists():
        raise FileExistsError(destination)
    files = verify_task(source, digest)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staged = Path(temp) / "task"
        for path in files:
            if path.resolve() != path or not path.is_file():
                raise ValueError(f"Unexpected linked package file: {path.name}")
            target = staged / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            content_hash = hashlib.sha256(target.read_bytes()).digest()
            # Use past, portable timestamps; whole seconds also distinguish files
            # on hosts where the builder rounds away subsecond precision.
            seconds = 946684800 + int.from_bytes(content_hash[:4], "big") % 631152000
            nanos = int.from_bytes(content_hash[4:8], "big") % 1_000_000_000
            stamp_ns = seconds * 1_000_000_000 + nanos
            os.utime(target, ns=(stamp_ns, stamp_ns))
            shutil.copymode(path, target)
        verify_task(staged, digest)
        staged.rename(destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=("v1.0.2", "v1.0.3"), default="v1.0.2")
    parser.add_argument("--tasks-dir", type=Path)
    parser.add_argument("--output", type=Path, required=True, help="New directory for staged packages")
    parser.add_argument("--task", action="append", help="Benchmark task name, repeatable; defaults to all 36")
    args = parser.parse_args()
    tasks = dataset_lock(args.version)["tasks"]
    names = sorted(tasks if args.task is None else set(args.task))
    if set(names) - tasks.keys():
        parser.error("Unknown task name")
    directory = (args.tasks_dir or default_tasks_dir(args.version)).resolve()
    output = args.output.resolve()
    if output.is_relative_to(directory):
        parser.error("Choose an output directory outside the download")
    output.mkdir(parents=True, exist_ok=False)
    for name in names:
        source = task_directory(directory, name, tasks[name])
        stage_task(source, output / source.name, tasks[name]["digest"])
    print(f"Verified and staged {len(names)} tasks in {output}")


if __name__ == "__main__":
    main()
