import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from support import ROOT, SKILLS, invoke


class PortableChecks(unittest.TestCase):
    def test_each_skill_in_isolation_and_without_writing_to_its_directory(self):
        catalog = json.loads((ROOT / 'catalog.json').read_bytes())
        for item in catalog['skills']:
            name = item['name']
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                dest = Path(temp) / 'isolated package' / name
                shutil.copytree(SKILLS / name, dest)
                original = {p: p.read_bytes() for p in dest.rglob('*') if p.is_file()}
                report = invoke(name, '--demo', skill_dir=dest, cwd=temp)
                self.assertEqual(report['status'], 'review')
                self.assertEqual({f['code'] for f in report['findings']}, set(item['demo']))
                self.assertEqual(invoke(name, '--fixed', skill_dir=dest, cwd=temp)['status'], 'pass')
                self.assertEqual(original, {p: p.read_bytes() for p in dest.rglob('*') if p.is_file()})

    def test_invalid_json_is_not_a_clean_result_and_no_secret_values_are_echoed(self):
        with tempfile.TemporaryDirectory() as temp:
            bad = Path(temp) / 'malformed.json'
            for sample in ['{"key": "private-marker", "key": 2}', '[1e999]', '[NaN]', 'private-marker']:
                bad.write_text(sample)
                report = invoke('json-shape', bad, bad)
                self.assertEqual(report['status'], 'error')
                self.assertNotIn('private-marker', json.dumps(report))

    def test_input_limits_and_links(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / 'sample'
            for data in (b'\xff', b'{}\x00', b' ' * (2 * 1024 * 1024) + b'{}'):
                p.write_bytes(data)
                self.assertEqual(invoke('json-shape', p, p)['status'], 'error')
            p.write_bytes(b'{}')
            link = Path(temp) / 'link'
            link.symlink_to(p)
            self.assertEqual(invoke('json-shape', link, p)['status'], 'error')
            self.assertEqual(invoke('json-shape', p, '--demo')['status'], 'error')

    def test_truncation_does_not_hide_the_total(self):
        with tempfile.TemporaryDirectory() as temp:
            a, b = Path(temp) / 'en', Path(temp) / 'fr'
            a.write_text(json.dumps({f'key{n}': 'source' for n in range(105)}))
            b.write_text('{}')
            report = invoke('i18n-parity', a, b)
            self.assertEqual(report['omitted'], 5)
            self.assertEqual(len(report['findings']), 100)


class PackagePolicy(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ('skills', '.claude-plugin', '.codex-plugin', '.agents'):
            shutil.copytree(ROOT / name, self.root / name)
        for file in ('LICENSE', 'catalog.json', 'skills.lock.json'):
            shutil.copyfile(ROOT / file, self.root / file)
        self.one = self.root / 'skills' / 'i18n-parity'

    def expect_block(self, reason):
        result = subprocess.run([sys.executable, '-I', '-B', '-S', ROOT / 'tools/verify.py', '--root', self.root],
                                capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(reason, result.stderr)

    def test_new_hook_configuration(self):
        (self.root / '.claude-plugin/hooks.json').write_text('{}')
        self.expect_block('Unexpected content')

    def test_hidden_grant_or_nested_skill(self):
        (self.one / 'examples' / 'SKILL.md').write_text('not part of the release')
        self.expect_block('unexpected examples')

    def test_new_import_stopped_before_execution(self):
        script = self.one / 'scripts/check.py'
        script.write_text('import socket\n' + script.read_text())
        self.expect_block('unapproved import')

    def test_text_only_edits_still_change_the_lock(self):
        guide = self.one / 'SKILL.md'
        guide.write_text(guide.read_text() + '\nA different procedure.\n')
        self.expect_block('skills.lock.json')

    def test_unicode_redirection_and_symlink(self):
        guide = self.one / 'SKILL.md'
        guide.write_text(guide.read_text() + '\n\u202e\n')
        self.expect_block('Invisible controls')
        guide.unlink()
        guide.symlink_to(ROOT / 'skills' / self.one.name / 'SKILL.md')
        self.expect_block('single regular file')

    def test_untrusted_instructions_and_substituted_runner(self):
        guide = self.one / 'SKILL.md'
        original = guide.read_text()
        guide.write_text(original + '\n<!-- hidden note -->')
        self.expect_block('active instruction')
        guide.write_text(original)
        script = self.one / 'scripts/check.py'
        script.write_text(script.read_text() + '\nraise SystemExit(0)\n')
        self.expect_block('generated content')
