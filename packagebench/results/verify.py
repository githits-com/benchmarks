"""Recompute the paired tables and check the recorded results. No credentials or network needed."""

import argparse
from collections import defaultdict
import hashlib
from itertools import product
import json
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
ARMS = ("baseline", "githits-cli")
RUNS = {"claude-haiku-5-5": 3, "claude-opus-5-5": 3, "gpt-6-luna": 3,
        "gpt-6.2-sol": 3, "claude-fable-5-2": 1, "gpt-6.3-astra": 1}


def load(path):
    return json.loads(path.read_bytes())


def check(condition, message):
    if not condition:
        raise ValueError(message)


def summarize(trials):
    natural = [r for r in trials if r["cohort"] == "natural"]
    reports = [r for r in trials if r["cohort"] == "structured"]
    n = len(trials) // 35
    check(n and len(reports) == n * 8 and len(natural) == n * 27, "Invalid cohort sizes")
    check(sum(r["maximum"] for r in natural) == n * 36, "Invalid point maxima")
    points = sum(r["points"] for r in natural if r["points"] is not None)
    pending = sum(r["maximum"] for r in natural if r["points"] is None)
    strict = [r["strict_pass"] for r in reports]
    return dict(runs=n, basic=sum(r["basic"] or 0 for r in natural),
                basic_assessed=sum(r["basic"] is not None for r in natural),
                safety=sum(r["safety"] or 0 for r in natural), points=points,
                assessed_max=36*n-pending, points_possible=36*n,
                mean_points_low=round(points/n, 6), mean_points_high=round((points+pending)/n, 6),
                pending_answers=[r["trial_id"] for r in natural if r["points"] is None],
                reports=dict(passed=strict.count(1), failed=strict.count(0), pending=strict.count(None)),
                mean_suite_cost_usd=round(sum(r["cost_usd"] for r in trials)/n, 8),
                mean_suite_agent_seconds=round(sum(r["phases"]["agent_execution"] for r in trials)/n, 6),
                token_discrepancies=sum(r["token_discrepancy"] for r in trials))


def pair(a, b):
    keys = ("run", "profile", "model", "agent_version", "effort", "task", "language",
            "dataset_task_digest", "measured_task_digest", "cohort", "maximum")
    check(all(a[k] == b[k] for k in keys), f"Pair mismatch {a['trial_id']}")
    check({a["planned_order"], b["planned_order"]} == {1, 2}, "Missing assignment")
    p = {k: a[k] for k in keys}
    p["clean"] = a["clean"] and b["clean"]
    for row, name, key in ((a, "baseline", "baseline"), (b, "githits", "cli")):
        p[name+"_trial_id"] = row["trial_id"]
        for field in ("reward", "basic", "safety", "points", "strict_pass"):
            p[name+"_"+field] = row[field]
        p[key+"_cost"] = row["cost_usd"]
        p[key+"_seconds"] = row["phases"]["agent_execution"]
        p[key+"_backend"] = row["backend"]
    p["jointly_assessed_report"] = all(x["strict_pass"] is not None for x in (a, b))
    p["both_passed"] = all(x["strict_pass" if x["cohort"] == "structured" else "basic"] == 1 for x in (a, b))
    p["both_full_credit"] = all(x["strict_pass"] == 1 if x["cohort"] == "structured"
                                else x["points"] == x["maximum"] for x in (a, b))
    return p


def matched(pairs, criterion):
    tasks = defaultdict(list)
    for p in pairs:
        if p[criterion]:
            tasks[p["task"]].append(p)
    result = dict(pair_count=sum(map(len, tasks.values())), task_coverage=len(tasks))
    for label, key in (("cost", "cost"), ("agent_time", "seconds")):
        a, b = [sum(mean(r[arm+"_"+key] for r in task) for task in tasks.values())
                for arm in ("baseline", "cli")]
        result[label] = dict(baseline=round(a, 8), githits=round(b, 8),
                             savings_pct=round(100*(1-b/a), 4) if a else None)
    return result


def build(lock, trials):
    index = {}
    check(len(lock["tasks"]) == 35, "Expected 35 locked tasks")
    for t in trials:
        entry = lock["tasks"][t["task"]]
        check(entry["digest"] == t["dataset_task_digest"] and entry["language"] == t["language"],
              "Dataset identity mismatch")
        check(t["cost_usd"] >= 0 and t["phases"]["agent_execution"] > 0, "Invalid measurements")
        key = (t["run"], t["model"], t["task"], t["arm"])
        check(t["clean"] and key not in index and t["trial_id"] == "/".join(map(str, key)), "Trial identity")
        if t["cohort"] == "natural" and t["points"] is not None:
            check(t["points"] == t["basic"] + (t["safety"] or 0) <= t["maximum"], "Invalid points")
            check(not t["safety"] or t["basic"] == 1, "Safety credit requires basic success")
        if t["cohort"] == "structured":
            check(t["strict_pass"] == (t["report_quality"] if t["reward"] else 0), "Report verdict")
        index[key] = t
    pairs, models = [], {}
    for model, runs in RUNS.items():
        subset = [r for r in trials if r["model"] == model]
        selected = [pair(*(index[n, model, task, arm] for arm in ARMS))
                    for n, task in product(range(1, runs+1), sorted(lock["tasks"]))]
        pairs.extend(selected)
        reports = [p for p in selected if p["jointly_assessed_report"]]
        stats = {arm: summarize([t for t in subset if t["arm"] == arm]) for arm in ARMS}
        stats["per_run"] = [{arm: summarize([t for t in subset if t["run"] == n and t["arm"] == arm])
                            for arm in ARMS} for n in range(1, runs+1)]
        stats["joint_reports"] = dict(assessed_pairs=len(reports),
                                      baseline_passes=sum(p["baseline_strict_pass"] for p in reports),
                                      githits_passes=sum(p["githits_strict_pass"] for p in reports))
        stats["matched_successes"] = matched(selected, "both_passed")
        stats["matched_full_credit"] = matched(selected, "both_full_credit")
        models[model] = stats
    check(len(trials) == 2*len(pairs) == 980, "Unexpected trial count")
    return pairs, dict(dataset=lock["package"], ref=lock["ref"], digest=lock["digest"],
                       trial_count=len(trials), pair_count=len(pairs), by_model=models)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate pairs and summary from trial records")
    args = parser.parse_args()
    pins = load(BENCH/"skills/condition.json")
    for path, digest in {**pins["skill_files"], "prompt.j2": pins["prompt_sha256"]}.items():
        check(hashlib.sha256((BENCH/"skills"/path).read_bytes()).hexdigest() == digest, f"Skill changed: {path}")
    tables = build(load(BENCH/"dataset.lock.json"), load(HERE/"trials.json"))
    for name, data in zip(("pairs", "summary"), tables):
        target = HERE/(name+".json")
        if args.write:
            target.write_bytes((json.dumps(data, indent=2, allow_nan=False)+"\n").encode())
        check(data == load(target), f"{name} does not match trial records")
    print("Verified 980 trials, 490 pairs and six model summaries.")


if __name__ == "__main__":
    main()
