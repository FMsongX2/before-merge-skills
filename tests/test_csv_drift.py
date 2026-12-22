import unittest

from support import check, invalid


class CsvDriftTests(unittest.TestCase):
    def test_quoted_multiline_and_changed_row_mix(self):
        old = 'note,total\r\n"first, second\r\nthird",1\r\nlast,-2.5\r\n'
        new = 'note,total\nlast,-2.5\n"say ""yes""",4e2\nother,3\n'
        self.assertEqual(check("csv-drift", old, new), [])

    def test_column_replacement_and_shift(self):
        findings = check("csv-drift", "id,qty,old\n1,2,3\n", "qty,id,new\n2,1,4\n")
        self.assertCountEqual([(f["code"], f["path"]) for f in findings],
                              [("column-removed", "old"), ("column-added", "new"),
                               ("position-changed", "qty")])

    def test_insertion_can_break_positional_readers_without_reordering(self):
        findings = check("csv-drift", "a,b\n1,2\n", "a,x,b\n1,5,2\n")
        self.assertCountEqual([f["code"] for f in findings], ["column-added", "position-changed"])

    def test_numeric_flags_are_not_boolean(self):
        findings = check("csv-drift", "ok\nTrue\nFALSE\n", "ok\n0\n1\n")
        self.assertEqual([f["code"] for f in findings], ["type-changed"])
        self.assertIn("number", findings[0]["message"])
        self.assertIn("boolean", findings[0]["message"])

    def test_partial_padding_loss_and_empty_cells(self):
        old = "code,note\n00124,private-cell\n00456,other\n"
        new = 'code,note\n00124,private-cell\n456,""\n,more\n'
        findings = check("csv-drift", old, new)
        self.assertCountEqual([(f["code"], f["path"]) for f in findings],
                              [("padding-changed", "code"), ("empty-changed", "code"),
                               ("empty-changed", "note")])
        padding = next(f for f in findings if f["code"] == "padding-changed")
        self.assertIn("1/2", padding["message"])
        self.assertNotIn("00124", str(findings))
        self.assertNotIn("private-cell", str(findings))

    def test_all_empty_and_no_rows_are_distinct(self):
        old = "price\n12\n"
        for new, code in [('price\n""\n', "empty-changed"), ("price\n", "rows-changed")]:
            self.assertEqual([f["code"] for f in check("csv-drift", old, new)], [code])

    def test_invalid_headers_quoting_and_record_width(self):
        for bad in ("", "a,a\n", "a,\n", "a,  \n", "a,b\n1\n", "a,b\n1,2,3\n",
                    'a,b\n"one,two\n', 'a,b\n"one"x,two\n', "a,b\n\n"):
            with self.subTest(bad=bad):
                invalid("csv-drift", "a,b\n1,2\n", bad)
