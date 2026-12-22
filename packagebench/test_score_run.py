"""Offline checks for trial identity and joint report counts."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from profiles import MODELS, agent_config, harness, load_guidance
from run import save
from score_run import grade_run, joint_reports, load
from stage_tasks import dataset_lock


class ScoreRunTests(unittest.TestCase):
    def make_pair(self, model):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        lock = dataset_lock()
        profile = harness(model)
        _, pins = load_guidance(profile)
        task = "botocore-runtime-advisory-review"
        entry = lock["tasks"][task]
        schedule = {"model": MODELS[model], "profile": profile, "dataset": lock["ref"], "seed": 42, "trials": []}
        for arm in ("githits", "vanilla"):
            treatment = arm == "githits"
            job = f"{task}-{arm}"
            agent = agent_config(model, treatment, self.root / (arm + ".j2"))
            config = self.root / (job + ".json")
            save(config, {"agents": [agent]})
            schedule["trials"].append({"arm": arm, "task": task, "task_digest": entry["digest"],
                                       "config": config.name,
                                       "config_sha256": hashlib.sha256(config.read_bytes()).hexdigest()})
            trial = self.root / "jobs" / job / "trial"
            (trial / "agent").mkdir(parents=True)
            save(trial / "result.json", {"task_name": entry["package"], "config": {"agent": agent}})
            save(trial / "verifier-image-parity.json", {"status": "verified"})
            save(trial / "agent/skill-surface.json", {"profile": profile, "arm": arm,
                 "skill_files": pins["skill_files"] if treatment else {},
                 "githits_cli": pins["githits_cli"] if treatment else None})
        self.native = trial
        save(self.root / "schedule.json", schedule)
        self.scorer = Mock()
        self.scorer.verify.return_value = ({}, lock["manifest_digest"])
        self.scorer.grade.return_value = {"task": entry["package"], "cohort": "structured", "strict_pass": 1}

    def grade(self):
        return grade_run(self.root, self.scorer, None, False)

    def test_both_harnesses(self):
        for model in ("haiku", "luna"):
            with self.subTest(model=model):
                self.make_pair(model)
                self.assertEqual(self.grade()["joint_reports"]["assessed_pairs"], 1)

    def test_reject_swapped_trial(self):
        self.make_pair("haiku")
        path = self.native / "result.json"
        for key, value in (("model_name", MODELS["opus"]), ("import_path", "other:Agent"),
                           ("version", "0.0.0"), ("reasoning_effort", "low")):
            with self.subTest(key=key):
                original = load(path)
                changed = load(path)
                agent = changed["config"]["agent"]
                (agent if key in agent else agent["kwargs"])[key] = value
                save(path, changed)
                with self.assertRaisesRegex(ValueError, "agent mismatch"):
                    self.grade()
                save(path, original)
        self.scorer.grade.assert_not_called()

    def test_reject_receipt_in_another_directory(self):
        self.make_pair("luna")
        other = self.native.parent / "other/agent"
        other.mkdir(parents=True)
        (self.native / "agent/skill-surface.json").rename(other / "skill-surface.json")
        with self.assertRaisesRegex(ValueError, "verification record"):
            self.grade()

    def test_shared_denominator(self):
        def rows(scores):
            return {"trials": [{"cohort": "structured", "task": str(i), "strict_pass": score}
                               for i, score in enumerate(scores)] + [{"cohort": "natural"}]}

        arms = {"vanilla": rows([1, 0, None, 1]), "githits": rows([1, 1, 1, None])}
        self.assertEqual(joint_reports(arms), {"assessed_pairs": 2, "tasks": ["0", "1"],
                                               "baseline_passes": 1, "githits_passes": 2})
