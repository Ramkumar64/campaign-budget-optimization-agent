import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CODE_DIR = PROJECT_ROOT / "code"
sys.path.insert(0, str(CODE_DIR))

from main import run


class SampleRegressionTests(unittest.TestCase):
    def test_all_37_worked_sample_allocations_match(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "sample_output.csv"
            run(
                input_path=PROJECT_ROOT / "dataset" / "sample_marketing_requests.csv",
                output_path=output,
                trace_dir=None,
            )
            with output.open(encoding="utf-8", newline="") as f:
                actual = {r["case_id"]: r for r in csv.DictReader(f)}
            with (PROJECT_ROOT / "dataset" / "sample_output.csv").open(encoding="utf-8", newline="") as f:
                expected = {r["case_id"]: r for r in csv.DictReader(f)}

            self.assertEqual(set(actual), set(expected))
            def normalized(cell):
                items = json.loads(cell)
                return sorted(
                    items,
                    key=lambda x: (
                        x.get("ad_variant_id", ""),
                        x.get("scope", {}).get("scope_id", ""),
                        float(x.get("allocation_usd", 0)),
                    ),
                )
            for case_id in expected:
                self.assertEqual(
                    normalized(actual[case_id]["allocations_json"]),
                    normalized(expected[case_id]["allocations_json"]),
                    case_id,
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
