import sys
import unittest
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))

from data.loader import load_requests
from data.retrieval import retrieve_case_evidence
from engine.limits import (
    resolve_limit_records,
    build_funding_constraint,
)


class LimitResolverIntegrationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.requests = {
            request["case_id"]: request
            for request in load_requests()
        }

    def resolve_case(self, case_id):
        request = self.requests[case_id]
        evidence = retrieve_case_evidence(request)

        resolved = resolve_limit_records(
            evidence["ad_limits"],
            request["as_of"],
            request["decision_deadline"],
        )

        return {
            key: build_funding_constraint(state)
            for key, state in resolved["by_scope_ad"].items()
        }

    def test_signed_clearance_supersedes_provisional(self):
        result = self.resolve_case("case_50")
        constraint = result[("scope_287", "ad_01")]

        self.assertEqual(constraint["funding_status"], "fundable")
        self.assertEqual(constraint["max_spend_usd"], 47.0)

    def test_indivisible_booking_preserves_full_price(self):
        result = self.resolve_case("case_54")
        constraint = result[("scope_336", "ad_41")]

        self.assertEqual(
            constraint["constraint_type"],
            "indivisible_reservation",
        )
        self.assertEqual(constraint["required_spend_usd"], 150.0)

    def test_finance_terms_are_not_generic_spend_caps(self):
        result = self.resolve_case("case_59")
        constraint = result[("scope_340", "ad_101")]

        self.assertEqual(
            constraint["constraint_type"],
            "reservation_finance_only",
        )
        self.assertIsNone(constraint["max_spend_usd"])
        self.assertEqual(
            constraint["finance_terms"][0]["limit_id"],
            "ad-limit_737",
        )

    def test_positive_operational_approval_is_fundable(self):
        result = self.resolve_case("case_115")
        constraint = result[("scope_704", "ad_09")]

        self.assertEqual(constraint["funding_status"], "fundable")
        self.assertEqual(constraint["max_spend_usd"], 125.0)

    def test_zero_capacity_operational_approval_blocks_funding(self):
        result = self.resolve_case("case_557")
        constraint = result[("scope_1017", "ad_50")]

        self.assertEqual(constraint["funding_status"], "blocked")
        self.assertEqual(constraint["max_spend_usd"], 0.0)
        self.assertEqual(constraint["remaining_capacity"], 0)

    def test_other_local_capacity_remains_available(self):
        result = self.resolve_case("case_557")
        constraint = result[("scope_1018", "ad_51")]

        self.assertEqual(constraint["funding_status"], "fundable")
        self.assertEqual(constraint["max_spend_usd"], 62.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)