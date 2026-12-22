import unittest

from support import check, invalid


def suite(*outcomes):
    cases = ''.join(f'<testcase name="total">{outcome}</testcase>' for outcome in outcomes)
    return f'<testsuite name="Cart">{cases}</testsuite>'


def codes(before, after):
    return [item['code'] for item in check('junit-diff', before, after)]


class JunitDiffTests(unittest.TestCase):
    def test_outcome_and_clean_recovery(self):
        for tag in ('failure', 'error', 'skipped', 'flakyFailure', 'flakyError'):
            with self.subTest(tag=tag):
                changed = suite(f'<{tag}/>')
                expected = 'retry' if tag.startswith('flaky') else tag
                self.assertEqual(codes(suite(''), changed), [expected])
                self.assertEqual(codes(changed, suite('')), ['recovered'])
                self.assertEqual(codes(changed, changed), [])
        self.assertEqual(codes(suite('<failure/>'), suite('<error/>')), ['error'])
        self.assertEqual(codes(suite('<failure/>'), suite()), ['missing'])

    def test_retry_does_not_mask_terminal_failure(self):
        after = suite('<failure/><rerunFailure/><rerunError/>')
        self.assertCountEqual(codes(suite(''), after), ['failure', 'retry'])
        self.assertEqual(codes(suite('<failure/>'), after), ['retry'])

    def test_duplicates_compare_multiplicities_not_order(self):
        baseline = suite('', '<error/>')
        self.assertEqual(codes(baseline, suite('<error/>', '')), [])
        self.assertEqual(codes(baseline, suite('<error/>')), ['missing'])
        self.assertEqual(codes(baseline, suite('<error/>', '', '')), [])
        self.assertEqual(codes(baseline, suite('<error/>', '<error/>')), ['error'])
        self.assertEqual(codes(baseline, suite('', '')), ['recovered'])

    def test_same_name_in_distinct_suites_and_classes(self):
        template = '''<testsuites xmlns="urn:tests"><testsuite name="outer">
          <testsuite name="one"><testcase name="a" classname="X">{}</testcase>
          <testcase name="a" classname="Y">{}</testcase></testsuite>
          <testsuite name="two"><testcase name="a" classname="X">{}</testcase></testsuite>
        </testsuite></testsuites>'''
        report = template.format('<failure/>', '', '')
        self.assertEqual(codes(report, report.replace(' xmlns="urn:tests"', '')), [])
        for after in (template.format('', '<failure/>', ''), template.format('', '', '<failure/>')):
            self.assertCountEqual(codes(report, after), ['failure', 'recovered'])

    def test_sensitive_fields_never_appear_in_findings(self):
        template = '''<testsuite name="private-suite"><testcase name="/private/name"
          classname="private-class" file="private-path">{}</testcase>
          <system-out>private-log</system-out></testsuite>'''
        failure = '<failure message="private-message">private-body</failure>'
        findings = check('junit-diff', template.format(''), template.format(failure))
        self.assertEqual([f['code'] for f in findings], ['failure'])
        self.assertNotIn('private', str(findings))

    def test_invalid_or_unsafe_xml(self):
        for report in ('<other/>', '<testsuite>', '<testsuite tests="3"/>',
                       '<testsuite><testcase/></testsuite>',
                       '<testsuites><testcase name="a"/></testsuites>',
                       '<!DOCTYPE testsuite><testsuite/>',
                       '<!DOCTYPE testsuite [<!ENTITY sample "abc">]><testsuite/>',
                       '<!DOCTYPE testsuite SYSTEM "not-a-report"><testsuite/>'):
            with self.subTest(report=report):
                invalid('junit-diff', suite(''), report)
