"""Test the installed interface, not an imported copy of the rule."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'skills'


def invoke(name, *args, skill_dir=None, cwd=None):
    directory = skill_dir or SKILLS / name
    result = subprocess.run([sys.executable, '-I', '-B', '-S', directory / 'scripts/check.py',
                             '--json', *args], capture_output=True, cwd=cwd, timeout=10)
    if result.returncode not in (0, 1, 2) or result.stderr:
        raise AssertionError((name, result.returncode, result.stderr[:1200]))
    report = json.loads(result.stdout)
    if report['skill'] != name or report['status'] != ('pass', 'review', 'error')[result.returncode]:
        raise AssertionError(report)
    if (result.returncode == 1) != bool(report['findings']):
        raise AssertionError(report)
    return report


def pair(name, before, after):
    is_json = (SKILLS / name / 'examples/before.json').is_file()
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for label, value in [('base', before), ('candidate', after)]:
            path = Path(tmp) / label
            path.write_text(json.dumps(value) if is_json else value, encoding='utf-8')
            paths.append(path)
        return invoke(name, *paths, cwd=tmp)


def check(name, before, after):
    report = pair(name, before, after)
    if report['status'] == 'error':
        raise AssertionError(report)
    return report['findings']


def invalid(name, before, after):
    report = pair(name, before, after)
    if report['status'] != 'error' or not report.get('error'):
        raise AssertionError(report)
    return report
