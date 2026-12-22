import unittest

from support import check, invalid


class EnvParityTests(unittest.TestCase):
    def test_key_list_preserves_case_and_reports_each_duplicate_once(self):
        result = check('env-parity', 'LANG\nLANG\nTZ', 'lang\nTZ\nTZ\nTZ')
        self.assertCountEqual([(item['code'], item['path']) for item in result], [
            ('duplicate-reference', 'LANG'), ('missing-key', 'LANG'),
            ('extra-key', 'lang'), ('duplicate-key', 'TZ'),
        ])

    def test_bare_key_is_not_an_empty_assignment(self):
        self.assertEqual(check('env-parity', 'MODE=demo\nSIZE=',
                               'export SIZE # provided separately\r\nMODE\r\n'), [])

    def test_blank_required_assignments_include_shadowed_occurrences(self):
        result = check('env-parity', 'A\nB\nC\nD',
                       'A= # note\nB=\'  \'\nC="" # note\nD=\nD=demo\nX=')
        self.assertCountEqual([(item['code'], item['path']) for item in result], [
            ('empty-required', key) for key in 'ABCD'
        ] + [('duplicate-key', 'D'), ('extra-key', 'X')])

    def test_literals_and_comments_do_not_cause_drift(self):
        candidate = '''export A = "# demo" # note
B='a # b'
C=demo#tag
D=${NOT_EXPANDED}
E="a\\"b"
F=#tag
'''
        self.assertEqual(check('env-parity', 'A\nB\nC\nD\nE\nF', candidate), [])

    def test_never_echo_values_or_comments_on_drift(self):
        result = check('env-parity', 'OLD=PRIVATE_LEFT',
                       'NEW=PRIVATE_RIGHT # DONT_PRINT\nNEW=$(SYNTHETIC)')
        for marker in ('PRIVATE_LEFT', 'PRIVATE_RIGHT', 'DONT_PRINT', 'SYNTHETIC'):
            self.assertNotIn(marker, str(result))

    def test_invalid_syntax(self):
        for text in ('export 42=demo', 'A="unfinished', "A='demo' more", 'A B', 'A=x\\\nB=y'):
            with self.subTest(text=text):
                invalid('env-parity', 'A', text)
