import unittest

from support import check, invalid


class NpmExportsTests(unittest.TestCase):
    def diff(self, before, after):
        return check('npm-exports', {'exports': before}, {'exports': after})

    def test_relocation_and_added_subpaths_keep_access(self):
        self.assertEqual(self.diff('./index.js', {
            '.': {'import': './new.mjs', 'default': './new.cjs'},
            './extra': './extra.js',
        }), [])

    def test_lost_require_but_not_import(self):
        result = self.diff({'import': './esm.js', 'require': './cjs.js'}, {'import': './new.js'})
        self.assertEqual([(r['code'], r['path']) for r in result], [('condition-lost', '.')])
        self.assertIn('require', result[0]['message'])
        self.assertNotIn('import', result[0]['message'])

    def test_node_and_browser_profiles_differ(self):
        result = self.diff({'browser': './web.js', 'node': './node.js'}, {'node': './server.js'})
        self.assertIn('browser import', result[0]['message'])
        self.assertNotIn('default', result[0]['message'])

    def test_types_shadowed_by_earlier_default(self):
        result = self.diff({'types': './api.d.ts', 'default': './api.js'},
                           {'default': './api.js', 'types': './api.d.ts'})
        self.assertEqual([r['code'] for r in result], ['types-fallback'])

    def test_explicit_null_stops_but_unmatched_nested_conditions_fall_through(self):
        self.assertEqual(self.diff('./api.js', {'import': {'custom': './other.js'},
                                                'default': [None, './api.js']}), [])
        result = self.diff('./api.js', {'import': None, 'default': './api.js'})
        self.assertEqual(result[0]['code'], 'condition-lost')
        self.assertIn('import', result[0]['message'])

    def test_specific_pattern_and_exact_exclusions_override_broad_map(self):
        before = {'./tools/a.js': './a.js', './tools/b.js': './b.js', './tools/c.js': './c.js'}
        after = {'./*': './lib/*', './tools/*': None, './tools/*.js': './lib/*.js', './tools/b.js': None}
        self.assertEqual([(r['code'], r['path']) for r in self.diff(before, after)],
                         [('entry-lost', './tools/b.js')])

    def test_new_exact_block_and_pattern_hiding_previous_access(self):
        result = self.diff({'./*': './lib/*.js'}, {'./*': './lib/*.js', './a': None, './private/*': None})
        self.assertEqual({(r['code'], r['path']) for r in result},
                         {('entry-lost', './a'), ('pattern-review', './private/*')})

    def test_replaced_pattern_needs_concrete_imports(self):
        result = self.diff({'./utils/*': './lib/*'}, {'./*': './*'})
        self.assertEqual([r['code'] for r in result], ['pattern-review'])

    def test_legacy_resolution_is_not_assumed(self):
        plain = {'name': 'sample', 'main': './index.js'}
        mapped = {'exports': {'./a': './a.js'}}
        self.assertEqual({r['code'] for r in check('npm-exports', plain, mapped)},
                         {'exports-added', 'root-blocked'})
        self.assertEqual([r['code'] for r in check('npm-exports', mapped, plain)], ['exports-removed'])
        self.assertEqual(check('npm-exports', plain, {'main': './new.js'}), [])

    def test_reject_malformed_maps_and_packages(self):
        for data in ([], {}, {'name': 4}, {'main': []}, {'exports': True},
                     {'exports': {'.': './ok.js', 'default': './x.js'}},
                     {'exports': {'./x': {'./nested': './x.js'}}},
                     {'exports': {'import': './ok.js', 'unknown': [12]}},
                     {'exports': './lib/../x.js'}, {'exports': {'./a**': './x.js'}}):
            with self.subTest(data=data):
                invalid('npm-exports', {'name': 'sample'}, data)
