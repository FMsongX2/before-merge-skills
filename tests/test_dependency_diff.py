import unittest

from support import check, invalid


class DependencyDiffTests(unittest.TestCase):
    def diff(self, before, after):
        return check('dependency-diff', {'name': 'sample', **before}, {'name': 'sample', **after})

    def test_runtime_addition_and_removal(self):
        rows = self.diff({'dependencies': {'old-lib': '1'}}, {'dependencies': {'@demo/new-lib': '2'}})
        self.assertEqual({(r['code'], r['path']) for r in rows},
                         {('runtime-added', '@demo/new-lib'), ('dependency-removed', 'old-lib')})

    def test_optional_overrides_regular_and_can_become_required(self):
        before = {'dependencies': {'ink': '1'}, 'optionalDependencies': {'ink': '2'}}
        self.assertEqual(self.diff(before, {'optionalDependencies': {'ink': '2'}}), [])
        rows = self.diff(before, {'dependencies': {'ink': '2'}})
        self.assertEqual([r['code'] for r in rows], ['runtime-added'])
        self.assertIn('optional', rows[0]['message'])

    def test_runtime_to_optional_and_peer_to_runtime(self):
        runtime = {'dependencies': {'ink': '1'}}
        rows = self.diff(runtime, {'optionalDependencies': {'ink': '1'}})
        self.assertEqual(rows[0]['code'], 'role-change')
        rows = self.diff({'peerDependencies': {'ink': '2'}}, runtime)
        self.assertEqual({r['code'] for r in rows}, {'runtime-added', 'major-change'})

    def test_required_peer_is_distinct_from_development_copy(self):
        required = {'peerDependencies': {'ink': '^2'}, 'devDependencies': {'ink': '2.0.0'}}
        optional = {**required, 'peerDependenciesMeta': {'ink': {'optional': True}}}
        rows = self.diff(optional, required)
        self.assertEqual([r['code'] for r in rows], ['peer-required'])
        self.assertIn('optional peer', rows[0]['message'])
        self.assertEqual(self.diff(required, optional)[0]['code'], 'role-change')
        bumped = {**required, 'peerDependencies': {'ink': '^3'}}
        self.assertEqual({r['code'] for r in self.diff(optional, bumped)}, {'peer-required', 'major-change'})

    def test_partial_and_zero_major_range_bounds(self):
        for start, end, expected in [('1', '^1.0.0', []), ('^0.0', '0.0', []),
                                     ('^0.2.1', '~0.2.0', []), ('~1.2', '^1', []),
                                     ('^0.0.4', '^0.0.5', ['range-loss']),
                                     ('^2', '~2.3.0', ['range-loss']), ('1.2.0', '2', ['major-change'])]:
            with self.subTest(start=start, end=end):
                rows = self.diff({'peerDependencies': {'a': start}}, {'peerDependencies': {'a': end}})
                self.assertEqual([r['code'] for r in rows], expected)

    def test_opaque_changes_require_review_without_showing_values(self):
        for spec in ('workspace:private-label', 'file:private-folder', 'next', '1.0.0-beta', '1 || 2'):
            with self.subTest(spec=spec):
                current = {'dependencies': {'a': spec}}
                rows = self.diff({'dependencies': {'a': '1'}}, current)
                self.assertEqual([r['code'] for r in rows], ['spec-review'])
                self.assertNotIn(spec, str(rows))
                self.assertEqual(self.diff(current, current), [])
                self.assertEqual({r['code'] for r in self.diff({}, current)}, {'spec-review', 'runtime-added'})

    def test_only_added_or_changed_install_scripts_without_content(self):
        rows = self.diff({'scripts': {'prepare': 'old-label', 'preinstall': 'removed-label'}},
                         {'scripts': {'prepare': 'new-label', 'postinstall': 'extra-label', 'test': 'test-label'}})
        self.assertEqual({r['path'] for r in rows}, {'scripts.prepare', 'scripts.postinstall'})
        self.assertNotIn('label', str(rows))

    def test_reject_invalid_shapes(self):
        for data in ([], {}, {'name': None}, {'dependencies': []}, {'devDependencies': {'a': 1}},
                     {'dependencies': {'bad name': '2'}}, {'optionalDependencies': {'a': ''}},
                     {'peerDependenciesMeta': {'a': {'optional': 'yes'}}}, {'scripts': {'install': []}}):
            with self.subTest(data=data):
                invalid('dependency-diff', data, {'name': 'sample'})
