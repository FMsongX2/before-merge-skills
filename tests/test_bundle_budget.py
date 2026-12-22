import unittest

from support import check, invalid


class BundleBudgetTests(unittest.TestCase):
    def test_growth_needs_absolute_and_relative_evidence(self):
        before = {"assets": {"tiny": 1, "big": 900000, "app.js": 200000, "empty": 0}}
        after = {"assets": {"tiny": 6000, "big": 921000, "app.js": 220000, "empty": 16384}}
        findings = check("bundle-budget", before, after)
        self.assertEqual([(f["code"], f["path"]) for f in findings], [
            ("asset-growth", "app.js"), ("asset-growth", "empty")
        ])

    def test_inventory_changes_do_not_guess_renames(self):
        before = {"assets": {"old.js": 120000}}
        after = {"assets": {"new.js": 120000, "badge.svg": 200}}
        findings = check("bundle-budget", before, after)
        self.assertCountEqual([f["code"] for f in findings], ["asset-removed", "large-addition"])

    def test_limits_survive_policy_changes_and_apply_independently(self):
        before = {"assets": {"a": 100}, "budget": {"assets": {"a": 100}}}
        after = {"assets": {"a": 101}, "budget": {"assets": {"a": 200}, "total": 101}}
        self.assertEqual([f["code"] for f in check("bundle-budget", before, after)], ["asset-over-budget"])
        after["assets"] = {"a": 100, "b": 2}
        self.assertEqual([f["code"] for f in check("bundle-budget", before, after)], ["total-over-budget"])
        after["assets"]["b"] = 1
        self.assertEqual(check("bundle-budget", before, after), [])

    def test_invalid_measurements_and_policy(self):
        for data in ([], {}, {"assets": []}, {"assets": {"../app": 4}},
                     {"assets": {"app": True}}, {"assets": {"app": 1.5}},
                     {"assets": {}, "budget": {"total": -1}},
                     {"assets": {}, "budget": {"assets": {"app": "42"}}},
                     {"assets": {}, "budgets": {}}):
            with self.subTest(data=data):
                invalid("bundle-budget", {"assets": {}}, data)
