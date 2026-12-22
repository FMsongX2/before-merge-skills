"""Build reproducible skill ZIPs and a gallery of actual checker outputs."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'dist'
RELEASE = OUT / 'release'
SITE = OUT / 'site'
PYTHON = [sys.executable, '-I', '-B', '-S']


def snapshot(directory, item, fixed):
    mode = '--fixed' if fixed else '--demo'
    run = subprocess.run([*PYTHON, directory / 'scripts/check.py', mode, '--json'],
                         capture_output=True, timeout=10)
    if run.returncode != (0 if fixed else 1) or run.stderr:
        raise ValueError(f"{item['name']} {mode}: {run.stdout!r} {run.stderr!r}")
    report = json.loads(run.stdout)
    expected = set() if fixed else set(item['demo'])
    if (report['skill'] != item['name'] or report['status'] != ('pass' if fixed else 'review')
            or report['omitted'] or {f['code'] for f in report['findings']} != expected):
        raise ValueError(f"{item['name']}: check the fixture and documented behavior")
    return report


def archive(target, files, prefix=''):
    # Stored (not compressed) so ZIP bytes don't depend on a platform's zlib.
    with ZipFile(target, 'w') as bundle:
        for rel in sorted(files):
            info = ZipInfo(rel.removeprefix(prefix), (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, (ROOT / rel).read_bytes())


def build():
    subprocess.run([*PYTHON, ROOT / 'tools/verify.py'], check=True)
    catalog = json.loads((ROOT / 'catalog.json').read_bytes())
    ledger = json.loads((ROOT / 'skills.lock.json').read_bytes())['sha256']
    version = catalog['version']
    for path in (OUT, RELEASE, SITE):
        if path.is_symlink():
            raise ValueError(f'Output path is a link: {path}')
        path.mkdir(exist_ok=True)
    for path in (RELEASE, SITE):
        if any(path.iterdir()):
            raise ValueError(f'{path} must be empty; move the previous build first')
    results = {}
    for item in catalog['skills']:
        name = item['name']
        directory = ROOT / 'skills' / name
        examples = {p.stem: p.read_text(encoding='utf-8').rstrip('\n')
                    for p in sorted((directory / 'examples').iterdir())}
        results[name] = {'demo': snapshot(directory, item, False), 'fixed': snapshot(directory, item, True)}
        paths = [p for p in ledger if p.startswith(f'skills/{name}/')]
        target = RELEASE / f'{name}.zip'
        archive(target, paths, 'skills/')
        item['sha256'] = sha256(target.read_bytes()).hexdigest()
        item['examples'] = examples
        item['results'] = results[name]
        item['files'] = {p.removeprefix(f'skills/{name}/'): ledger[p] for p in paths}
    archive(RELEASE / f'before-merge-skills-{version}.zip',
            [*ledger, 'skills.lock.json', 'LICENSE', 'README.md', 'README.ko.md', 'SECURITY.md',
             'site/mark.svg', 'site/preview.png'])
    (RELEASE / 'reports.json').write_bytes((json.dumps(results, indent=2) + '\n').encode())
    with (RELEASE / 'SHA256SUMS').open('w', encoding='ascii', newline='\n') as output:
        for path in sorted(RELEASE.iterdir()):
            if path.name != 'SHA256SUMS':
                print(sha256(path.read_bytes()).hexdigest(), path.name, sep='  ', file=output)
    for filename in ('index.html', 'catalog.js', 'style.css', 'mark.svg'):
        shutil.copyfile(ROOT / 'site' / filename, SITE / filename)
    (SITE / 'data.json').write_bytes(json.dumps(catalog, ensure_ascii=False).encode())
    print(f'{len(results)} independent skills · {len(results) * 2} recorded runs · {RELEASE}')


if __name__ == '__main__':
    build()
