import json
import tempfile
import unittest
from pathlib import Path

from freerun import Session
from freerun.models import JSONPolicy


class Models(unittest.TestCase):
    def test_model_controls_context(self):
        with tempfile.TemporaryDirectory() as folder:
            run = Session.create(
                Path(folder) / "j.sqlite", "Return a word", budget=3, mode="single"
            )
            prompts = []

            def generate(records):
                prompts.append(records)
                if len(prompts) == 1:
                    return '{"op":"context","value":{"budget":10000,"instructions":"edited"}}'
                return '{"op":"finish","answer":"done"}'

            result = run.run(JSONPolicy(generate))
            self.assertEqual(result["remaining"], 1)
            self.assertEqual(result["final"]["answer"], "done")
            self.assertIn("Return a word", prompts[-1][0]["content"])
            self.assertNotIn("edited", prompts[-1][0]["content"])
            self.assertNotIn('"fork"', prompts[-1][0]["content"])
            self.assertEqual(
                json.loads(prompts[-1][1]["content"])["context"]["budget"], 10000
            )
