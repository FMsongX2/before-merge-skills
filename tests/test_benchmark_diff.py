import unittest

from support import check, invalid


def snapshot(samples, unit='ms'):
    return {'render': {'unit': unit, 'measurements': samples}}


def codes(before, after):
    return [item['code'] for item in check('benchmark-diff', before, after)]


class BenchmarkDiffTests(unittest.TestCase):
    def test_direction_and_recovery(self):
        fast = snapshot([99, 100, 101, 100, 100])
        slow = snapshot([125, 124, 126, 125, 125])
        self.assertEqual(codes(fast, slow), ['slower'])
        self.assertEqual(codes(slow, fast), ['faster'])
        self.assertEqual(codes(fast, snapshot([100, 100, 100, 100, 2000])), [])

    def test_relative_cutoff_and_even_median(self):
        baseline = snapshot([0.1] * 6)
        self.assertEqual(codes(baseline, snapshot([0.109, 0.111] * 3)), [])
        self.assertEqual(codes(baseline, snapshot([0.111] * 6)), ['slower'])
        self.assertEqual(codes(baseline, snapshot([0.09] * 6)), [])

    def test_noise_suppresses_direction_in_both_reports(self):
        steady = snapshot([100] * 5)
        noisy = snapshot([60, 90, 130, 150, 160])
        self.assertEqual(codes(steady, noisy), ['noisy'])
        self.assertEqual(codes(noisy, steady), ['noisy'])
        moderate = snapshot([100, 108, 115, 122, 130])
        self.assertEqual(codes(steady, moderate), [])
        self.assertEqual(codes(moderate, steady), [])
        self.assertEqual(codes(snapshot([90] * 5), moderate), ['slower'])

    def test_insufficient_data_or_noncomparable_series(self):
        baseline = snapshot([100] * 5)
        short = snapshot([200] * 4)
        self.assertEqual(codes(baseline, short), ['too-few'])
        self.assertEqual(codes(short, baseline), ['too-few'])
        self.assertEqual(codes({}, short), ['too-few'])
        self.assertEqual(codes(baseline, snapshot([0.1] * 5, 's')), ['unit-changed'])
        self.assertEqual(codes(baseline, {}), ['removed'])
        self.assertEqual(codes({}, baseline), [])

    def test_invalid_even_if_unmatched(self):
        for report in ([], {'render': []}, {'render': {'unit': 'ms'}},
                       {'render': {'unit': 'ms', 'measurements': [1], 'mean': 1}},
                       {'/path': {'unit': 'ms', 'measurements': [1]}},
                       snapshot([1], 'requests'), snapshot([1], []), snapshot([]),
                       snapshot('1'), snapshot([1, None]), snapshot([True]),
                       snapshot([0]), snapshot([-1]), snapshot(['1'])):
            with self.subTest(report=report):
                invalid('benchmark-diff', {}, report)
