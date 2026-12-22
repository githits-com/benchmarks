"""Grade both arms of a completed PackageBench schedule with the downloaded scorer."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from profiles import MODELS, agent_config, harness
from run import verified_trial
from stage_tasks import dataset_lock


def load(path):
    return json.loads(path.read_bytes())


def agent_identity(agent):
    options = agent["kwargs"]
    return (agent["model_name"], agent["import_path"], options["version"], options["reasoning_effort"])


def joint_reports(arms):
    reports = {arm: {r["task"]: r["strict_pass"] for r in data["trials"] if r["cohort"] == "structured"}
               for arm, data in arms.items()}
    native, treatment = reports["vanilla"], reports["githits"]
    if native.keys() != treatment.keys():
        raise ValueError("Mismatched report tasks")
    paired = sorted(task for task in native if native[task] is not None and treatment[task] is not None)
    return {"assessed_pairs": len(paired), "tasks": paired,
            "baseline_passes": sum(native[t] for t in paired),
            "githits_passes": sum(treatment[t] for t in paired)}


def grade_run(directory, scorer, cache, jev):
    lock = dataset_lock()
    tasks, digest = scorer.verify()
    schedule = load(directory / "schedule.json")
    if digest != lock["manifest_digest"] or schedule["dataset"] != lock["ref"]:
        raise ValueError("The scorer, run and dataset lock must refer to the same release")
    model = next((name for name, value in MODELS.items() if value == schedule["model"]), None)
    if not model or harness(model) != schedule["profile"]:
        raise ValueError("Unexpected model or harness in schedule")
    inventory = {"vanilla": {}, "githits": {}}
    for plan in schedule["trials"]:
        task, arm = plan["task"], plan["arm"]
        expected = lock["tasks"][task]
        job = f"{task}-{arm}"
        config = directory / (job+".json")
        if (arm not in inventory or task in inventory[arm] or plan["task_digest"] != expected["digest"]
                or config.name != plan["config"] or hashlib.sha256(config.read_bytes()).hexdigest() != plan["config_sha256"]):
            raise ValueError(f"Unexpected or changed job {job}")
        trial = verified_trial(directory / "jobs" / job, schedule["profile"], arm)
        actual = load(trial / "result.json")
        agents = load(config)["agents"]
        pinned = agent_config(model, arm == "githits", directory / (arm + ".j2"))
        if (actual["task_name"] != expected["package"] or len(agents) != 1
                or agent_identity(agents[0]) != agent_identity(pinned)
                or agent_identity(actual["config"]["agent"]) != agent_identity(pinned)):
            raise ValueError(f"Task or agent mismatch for {job}")
        if load(trial / "verifier-image-parity.json")["status"] != "verified":
            raise ValueError(f"Missing verifier attestation for {job}")
        inventory[arm][task] = trial
    if not inventory["vanilla"] or inventory["vanilla"].keys() != inventory["githits"].keys():
        raise ValueError("Expected matched trials for both setups")
    result = {"dataset": lock["ref"], "model": schedule["model"], "seed": schedule["seed"],
              "missing_tasks": sorted(lock["tasks"].keys() - inventory["vanilla"].keys()), "arms": {}}
    for arm, trials in inventory.items():
        rows = [scorer.grade(trials[name], tasks, cache, jev) for name in sorted(trials)]
        result["arms"][arm] = {"summary": scorer.summarize(rows), "trials": rows}
    result["joint_reports"] = joint_reports(result["arms"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--tasks-dir", type=Path, default=Path(__file__).parent / "downloads/package-bench")
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--jev", action="store_true", help="Send uncached grading requests to Typesafe")
    args = parser.parse_args()
    # Only use a trusted download. The grader is executable Python.
    sys.path.insert(0, str(args.tasks_dir.resolve(strict=True)))
    import score

    print(json.dumps(grade_run(args.directory, score, args.cache, args.jev), indent=2))
