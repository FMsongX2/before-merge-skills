import unittest

from support import check, invalid


class I18nParityTests(unittest.TestCase):
    def test_translation_can_reorder_fields_and_change_literal_braces(self):
        source = {'card': ['{{label}} {name} {1} {0}', '50% done', '{{{name}}}']}
        target = {'card': ['{0} {1} {name} {{titre, ici}}', '50 % terminé', '{name}']}
        self.assertEqual(check('i18n-parity', source, target), [])

    def test_each_payload_change_matters(self):
        for target in ('{id} {0} {id}', '{name} {1} {name}', '{name} {0}',
                       '{name} {{0}} {name}'):
            with self.subTest(target=target):
                result = check('i18n-parity', {'a': '{name} {0} {name}'}, {'a': target})
                self.assertEqual([item['code'] for item in result], ['placeholder-changed'])

    def test_paths_types_and_subtrees(self):
        source = {'a/b': {'~': [True, None, 1, {'text': 'ready'}]}, 'old': {}}
        target = {'a/b': {'~': [1, 'ok', 1.0]}, 'new': {'key': 'text'}}
        result = check('i18n-parity', source, target)
        self.assertCountEqual([(item['code'], item['path']) for item in result], [
            ('type-changed', '/a~1b/~0/0'), ('type-changed', '/a~1b/~0/1'),
            ('missing-key', '/a~1b/~0/3'), ('missing-key', '/old'), ('extra-key', '/new'),
        ])

    def test_ambiguous_formats_never_pass_as_matching(self):
        for text in ('{n, plural, one {item} other {items}}', 'bad }', '{0:02d}',
                     '%1$s', '${name}', '{'):
            with self.subTest(text=text):
                result = check('i18n-parity', {'a': text}, {'a': text})
                self.assertEqual([item['code'] for item in result], ['format-review'])

    def test_values_and_field_names_remain_private(self):
        result = check('i18n-parity', {'a': 'SOURCE {PRIVATE}', 'b': 'HIDDEN'},
                       {'a': 'TARGET {OTHER}', 'b': 'UNSUPPORTED {'})
        for marker in ('SOURCE', 'PRIVATE', 'TARGET', 'OTHER', 'HIDDEN', 'UNSUPPORTED'):
            self.assertNotIn(marker, str(result))

    def test_not_a_locale_map(self):
        invalid('i18n-parity', ['text'], {})
        invalid('i18n-parity', {}, None)
