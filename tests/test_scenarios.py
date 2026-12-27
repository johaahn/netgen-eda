"""Tests unitaires des scénarios de routage un-par-fichier (examples/scenarios/) :
chaque fichier est exécutable seul via le runner pcbc, et l'agrégateur
examples/routing_scenarios_demo.py les rejoue tous."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCENARIOS_DIR = os.path.join(REPO, "examples", "scenarios")
SCENARIO_FILES = ["s_direct", "s_perpendicular", "s_layer_jump", "s_maze", "s_cross",
                  "s_ripup", "s_keepout_isolated", "s_detour", "s_s_board"]


class TestScenarioFiles(unittest.TestCase):
    def test_each_scenario_file_runs_with_pcbc(self):
        with tempfile.TemporaryDirectory() as d:
            work = os.path.join(d, "scenarios")
            shutil.copytree(SCENARIOS_DIR, work)
            env = dict(os.environ, PYTHONPATH=REPO)
            for name in SCENARIO_FILES:
                with self.subTest(scenario=name):
                    r = subprocess.run(
                        [sys.executable, "-m", "pcbc", os.path.join(work, name + ".py")],
                        cwd=d, env=env, capture_output=True, text=True, timeout=120,
                    )
                    self.assertEqual(r.returncode, 0, r.stderr[-2000:] + r.stdout[-2000:])
                    self.assertIn("@routing", r.stdout)
                    self.assertIn("OK", r.stdout)
                    self.assertNotIn("FAILED", r.stdout)

    def test_each_scenario_file_standalone(self):
        with tempfile.TemporaryDirectory() as d:
            work = os.path.join(d, "scenarios")
            shutil.copytree(SCENARIOS_DIR, work)
            env = dict(os.environ, PYTHONPATH=REPO)
            for name in SCENARIO_FILES:
                with self.subTest(scenario=name):
                    r = subprocess.run(
                        [sys.executable, os.path.join(work, name + ".py")],
                        cwd=d, env=env, capture_output=True, text=True, timeout=120,
                    )
                    self.assertEqual(r.returncode, 0, r.stderr[-2000:])
                    self.assertIn("OK  ", r.stdout)

    def test_aggregator_passes(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, PYTHONPATH=os.pathsep.join([REPO, os.path.join(REPO, "examples")]))
            r = subprocess.run(
                [sys.executable, os.path.join(REPO, "examples", "routing_scenarios_demo.py")],
                cwd=d, env=env, capture_output=True, text=True, timeout=180,
            )
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            self.assertIn("OK: tous les scénarios e2e passent", r.stdout)
            self.assertEqual(r.stdout.count("OK  "), len(SCENARIO_FILES))


if __name__ == "__main__":
    unittest.main()
