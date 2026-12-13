
import sys
import unittest
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))

from data.loader import load_requests
from data.retrieval import retrieve_case_evidence
from engine.eligibility import evaluate_case_eligibility


class EligibilityIntegrationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.requests = {
            request["case_id"]: request
            for request in load_requests()
        }

    def evaluate_case(self, case_id):
        request = self.requests[case_id]
        evidence = retrieve_case_evidence(request)
        results = evaluate_case_eligibility(request, evidence)

        return {
            (item["scope_id"], item["ad_id"]): item
            for item in results
        }

    def test_indivisible_bookings_preserve_full_prices(self):
        results = self.evaluate_case("case_54")

        ad_41 = results[("scope_336", "ad_41")]
        ad_42 = results[("scope_336", "ad_42")]

        self.assertEqual(ad_41["required_spend_usd"], 150.0)
        self.assertEqual(ad_41["effective_max_spend_usd"], 150.0)

        self.assertEqual(ad_42["required_spend_usd"], 71.0)
        self.assertEqual(ad_42["effective_max_spend_usd"], 71.0)

    def test_finance_terms_remain_specialized(self):
        results = self.evaluate_case("case_59")

        for ad_id in ["ad_101", "ad_102"]:
            item = results[("scope_340", ad_id)]

            self.assertEqual(
                item["constraint_type"],
                "reservation_finance_only",
            )
            self.assertIsNone(item["ad_max_spend_usd"])
            self.assertTrue(item["fundable"])
            self.assertEqual(item["funding_status"], "review_required")

    def test_positive_operational_approval_sets_ad_cap(self):
        results = self.evaluate_case("case_115")

        ad_09 = results[("scope_704", "ad_09")]
        ad_11 = results[("scope_705", "ad_11")]

        self.assertTrue(ad_09["fundable"])
        self.assertEqual(ad_09["effective_max_spend_usd"], 125.0)

        self.assertTrue(ad_11["fundable"])
        self.assertEqual(ad_11["effective_max_spend_usd"], 62.0)

    def test_blocked_ad_has_zero_effective_cap(self):
        results = self.evaluate_case("case_557")

        blocked = results[("scope_1017", "ad_50")]

        self.assertTrue(blocked["eligible"])
        self.assertFalse(blocked["fundable"])
        self.assertEqual(blocked["funding_status"], "blocked")
        self.assertEqual(blocked["effective_max_spend_usd"], 0.0)

    def test_independent_scope_capacity_remains_available(self):
        results = self.evaluate_case("case_557")

        backup = results[("scope_1018", "ad_51")]

        self.assertTrue(backup["fundable"])
        self.assertEqual(backup["effective_max_spend_usd"], 62.0)

    def test_peer_ads_are_not_fundable(self):
        results = self.evaluate_case("case_54")
        item = results[("scope_336", "ad_44")]

        self.assertFalse(item["fundable"])
        self.assertTrue(
            any(
                "Peer ad" in reason
                for reason in item["funding_reasons"]
            )
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
