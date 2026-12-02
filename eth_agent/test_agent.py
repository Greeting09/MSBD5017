import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .agent import ROOT, answer, validate_plan
from .evidence import EvidenceError, EvidenceStore


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.store = EvidenceStore(ROOT / "examples/daily_activity.csv",
            ROOT / "examples/evaluations.json", ROOT / "examples/metadata.json")

    def test_activity_trace(self):
        r = answer("Activity 2026-11-10 as_of 2026-11-13", self.store)
        self.assertEqual(r["evidence"][0]["source"]["line"], 42)
        self.assertIn("SYNTHETIC DEMO", r["answer"])
        self.assertTrue(all(v["z30"] is not None for v in r["evidence"][0]["metrics"].values()))

    def test_asof_prevents_future_observation(self):
        with self.assertRaisesRegex(EvidenceError, "最早"):
            self.store.get_daily_activity("2026-11-10", "2026-11-11")

    def test_insufficient_history(self):
        r = self.store.get_daily_activity("2026-10-10", "2026-11-13")
        self.assertIsNone(r["metrics"]["transaction_count"]["z30"])

    def test_out_of_range(self):
        with self.assertRaisesRegex(EvidenceError, "范围"):
            self.store.get_daily_activity("2027-01-01", "2027-01-03")

    def test_evaluation_and_verdict(self):
        r = answer("Evaluate transactions for 7 days lag 1", self.store)
        e = r["evidence"][0]
        self.assertEqual(e["delta_rmse_bp"], -5)
        self.assertIn("error increased", e["verdict"])
        self.assertIn("json_pointer", e["source"])

    def test_missing_result_is_not_fabricated(self):
        self.store.evaluations = []
        r = answer("Evaluate transactions", self.store)
        self.assertIn("missing", r["answer"])
        self.assertNotIn("delta_rmse_bp", r["evidence"][0])

    def test_missing_dates_clarify(self):
        r = answer("最近活动如何", self.store)
        self.assertFalse(r["evidence"])
        self.assertIn("date", r["answer"])

    def test_tool_allowlist(self):
        with self.assertRaises(EvidenceError):
            validate_plan({"calls": [{"tool": "system", "arguments": {}}]})

    def test_duplicate_evaluation(self):
        self.store.evaluations.append(self.store.evaluations[0])
        with self.assertRaisesRegex(EvidenceError, "重复"):
            self.store.get_signal_evaluation("transaction_count", 1, 0)

    def test_codex_planner_dispatch(self):
        plan = {"calls": [{"tool": "get_signal_evaluation", "arguments": {
            "metric": "active_addresses", "horizon": 1, "lag": 2}}], "clarification": None}
        with patch("eth_agent.agent.AppServer") as mock:
            mock.return_value.__enter__.return_value.complete.return_value = json.dumps(plan)
            r = answer("地址数有帮助吗？", self.store, backend="codex")
        self.assertEqual(r["evidence"][0]["lag"], 2)

    def test_real_csv_without_release_metadata_fails_closed(self):
        self.store.meta = {}
        with self.assertRaisesRegex(EvidenceError, "release_lag_days"):
            self.store.get_daily_activity("2026-11-10", "2026-11-13")

    def test_real_evaluation_csv(self):
        store = EvidenceStore(ROOT / "examples/daily_activity.csv",
            ROOT.parent / "eth_dex_baseline_four_indicators_evaluation.csv")
        self.assertEqual(len(store.evaluations), 24)
        for r in store.evaluations:
            e = store.get_signal_evaluation(r["metric"], r["horizon"], r["lag"])
            self.assertAlmostEqual(e["delta_rmse_bp"], -e["rmse_change_vs_dex_baseline_bp"])
            self.assertEqual(e["delta_ci95_bp"], [-e["change_ci_by_block"]["14"][1], -e["change_ci_by_block"]["14"][0]])
            self.assertIn("line", e["source"])
        result = answer("Evaluate all four for 7 days lag 1", store)
        self.assertEqual(len(result["evidence"]), 4)
        self.assertFalse(any("error" in e for e in result["evidence"]))

    def test_dex_is_baseline_not_extra_metric(self):
        self.assertIn("DEX is already", answer("Evaluate DEX", self.store)["answer"])


if __name__ == "__main__":
    unittest.main()
