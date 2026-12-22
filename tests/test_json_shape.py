import unittest

from support import check, invalid


class JsonShapeTests(unittest.TestCase):
    def test_presence_and_null_have_different_denominators(self):
        old = [[{"cost": 1}], [{"cost": 2}]]
        new = [[{"cost": 1}], [None, {"cost": None}, {}], []]
        findings = check("json-shape", old, new)
        messages = {(f["code"], f["path"]): f["message"] for f in findings}
        self.assertEqual(set(messages), {
            ("null-changed", "$/*/*"),
            ("presence-changed", "$/*/*/cost"),
            ("null-changed", "$/*/*/cost"),
        })
        self.assertIn("1/4", messages["null-changed", "$/*/*"])
        self.assertIn("2/3", messages["presence-changed", "$/*/*/cost"])
        self.assertIn("1/2", messages["null-changed", "$/*/*/cost"])

    def test_only_null_is_not_a_missing_field_or_a_new_non_null_type(self):
        findings = check("json-shape", {"limit": 3}, {"limit": None})
        self.assertEqual([f["code"] for f in findings], ["null-changed"])

    def test_boolean_in_later_batch_is_not_a_number(self):
        findings = check("json-shape", [[1]], [[1.5], [True]])
        self.assertEqual([f["path"] for f in findings], ["$/*/*"])
        self.assertIn("boolean", findings[0]["message"])
        self.assertIn("number", findings[0]["message"])

    def test_no_item_evidence_or_count_only_change(self):
        old = [{"lines": [{"qty": 1}]}]
        for new in ([], [{"lines": []}], [{"lines": [{"qty": 2.5}, {"qty": 1}]}]):
            self.assertEqual(check("json-shape", old, new), [])
            self.assertEqual(check("json-shape", new, old), [])

    def test_pointer_escapes_and_arrays_do_not_alias_literal_keys(self):
        old = [{"*": 1, "~2": 1, "a/b~": 1, "": 1}, [1]]
        new = [[False], {"*": False, "~2": False, "a/b~": False, "": False}]
        paths = [f["path"] for f in check("json-shape", old, new)]
        self.assertCountEqual(paths, ["$/*/~2", "$/*/~02", "$/*/a~1b~0", "$/*/", "$/*/*"])

    def test_branch_replacement_stops_at_first_changed_key(self):
        old = {"legacy": {"note": "private-old-cell"}}
        new = {"current": {"note": "private-new-cell"}}
        findings = check("json-shape", old, new)
        self.assertCountEqual([(f["code"], f["path"]) for f in findings],
                              [("key-missing", "$/legacy"), ("key-added", "$/current")])
        self.assertNotIn("private-", str(findings))

    def test_unsupported_nesting(self):
        value = {}
        for _ in range(150):
            value = [value]
        invalid("json-shape", {}, value)
