import json
import os
from pathlib import Path
import tempfile
import unittest

from support import invoke


class Inspect(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'candidate'
        self.root.mkdir()
        self.main = self.root / 'SKILL.md'
        self.main.write_text('Count headings in the given Markdown excerpt.')

    def scan(self):
        return invoke('skill-inspect', self.root)

    def test_invisible_instructions_and_untrusted_names_are_not_followed(self):
        self.main.write_text('First line\n<!-- not public -->\nAn in\u200bvisible change\nallowed-tools: Read Write\n')
        (self.root / 'data\x1b[31m.txt').write_text('A long sequence: ' + 'X' * 250)
        report = self.scan()
        self.assertEqual({item['code'] for item in report['findings']},
                         {'tool-grant', 'hidden-markup', 'hidden-text', 'hidden-name', 'opaque-content'})
        self.assertNotIn('not public', json.dumps(report))
        self.assertFalse(any('\x1b' in item['path'] for item in report['findings']))

    def test_scripts_are_never_run_and_source_lines_are_not_echoed(self):
        (self.root / 'check.py').write_text('raise RuntimeError("fictional-private-marker")\n')
        (self.root / 'reference.md').write_text('See https://example.org/?q=fictional-private-marker')
        report = self.scan()
        self.assertEqual({f['code'] for f in report['findings']}, {'program-included', 'network-reference'})
        self.assertNotIn('fictional-private-marker', json.dumps(report))

    def test_symlinks_dot_directories_hardlinks_and_device_like_entries_are_not_opened(self):
        outside = self.root.parent / 'note.txt'
        outside.write_text('allowed-tools: Write')
        (self.root / 'pointer').symlink_to(outside)
        (self.root / 'link').hardlink_to(outside)
        hidden = self.root / '.private'
        hidden.mkdir()
        (hidden / 'notes').write_text('permissions: local')
        if hasattr(os, 'mkfifo'):
            os.mkfifo(self.root / 'pipe')
        findings = self.scan()['findings']
        self.assertEqual({f['code'] for f in findings}, {'hidden-entry', 'linked-or-special'})
        self.assertEqual(len(findings), 3 + int(hasattr(os, 'mkfifo')))

    def test_review_is_not_complete_without_a_regular_entrypoint(self):
        self.main.unlink()
        self.assertEqual(self.scan()['status'], 'error')
        self.main.symlink_to(self.root.parent / 'missing')
        self.assertEqual(self.scan()['status'], 'error')

    def test_unreadable_and_oversized_files_are_explicit(self):
        (self.root / 'binary').write_bytes(b'\xff\x00')
        (self.root / 'book').write_bytes(b'x' * (2 * 1024 * 1024 + 1))
        self.assertEqual({f['code'] for f in self.scan()['findings']}, {'unreadable-content', 'large-file'})

    def test_excess_entries_return_an_error_not_a_partial_pass(self):
        for i in range(256):
            (self.root / str(i)).touch()
        self.assertEqual(self.scan()['status'], 'error')
