"""Check a Before Merge source tree as data. Never import or run its skills.

Run this file from a trusted checkout with -I -B -S. --sync is for maintainers
editing that checkout: it refreshes standalone runners, metadata and the lock.
"""
import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
REPO = 'https://github.com/FMsongX2/before-merge-skills'
MARK = '# Shared standalone runner.'
MODULES = {'ast', 'collections', 'csv', 'decimal', 'io', 'itertools', 'json',
           'math', 're', 'statistics', 'string', 'typing', 'xml.etree.ElementTree', 'urllib.parse'}
DENIED = {'eval', 'exec', 'open', 'input', 'globals', 'locals', 'vars', 'dir', 'getattr',
          'setattr', 'delattr', 'breakpoint', 'help', 'print', 'exit', 'quit', 'memoryview',
          'read', 'write', 'read_text', 'write_text', 'read_bytes', 'write_bytes', 'FileIO',
          'TextIOWrapper', 'open_code', 'system', 'popen', 'environ', 'getenv', 'urlopen',
          'load', 'dump', 'register_namespace', 'import_module', 'iterparse', 'sys', 'os',
          'socket', 'builtins', 'subprocess', 'requests', 'pickle', 'ctypes'}
DANGEROUS_TEXT = re.compile(
    r'(?i)(?:<!--|https?://|!\s*`|\$\(|\$\{|<\s*(?:script|iframe|object)\b|'
    r'\b(?:ignore|disregard|override)\b.{0,30}\b(?:previous|prior|system)\s+instructions|'
    r'\b(?:wget|curl|sudo|powershell|npx|pip\s+install)\b|[A-Za-z0-9+/]{220})')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(path, limit=256 * 1024):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, f'Not a single regular file: {path}')
    require(0 < info.st_size <= limit and not info.st_mode & 0o111, f'Empty, oversized or executable: {path}')
    data = path.read_bytes().decode('utf-8')
    require(not any(unicodedata.category(c) in ('Cf', 'Cc') and c not in '\n\t' for c in data),
            f'Invisible controls or non-LF line endings: {path}')
    return data


def directory(path):
    require(stat.S_ISDIR(path.lstat().st_mode), f'Expected a directory, not a link: {path}')
    return path


def entries(path):
    return {child.name for child in directory(path).iterdir()}


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), 'Duplicate JSON object key')
    return obj


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + '\n'


def check_code(source, name, ext):
    """Narrow policy for the pure rule prefix, not a general Python sandbox."""
    tree = ast.parse(source, filename=name)
    entry = 'inspect_text' if name == 'skill-inspect' else 'compare'
    require(any(isinstance(n, ast.FunctionDef) and n.name == entry for n in tree.body),
            f'{name}: missing {entry}')
    for key, value in [('SKILL', name), ('EXT', ext)]:
        matches = [n.value for n in tree.body if isinstance(n, ast.Assign) and
                   any(isinstance(t, ast.Name) and t.id == key for t in n.targets)]
        require(len(matches) == 1 and isinstance(matches[0], ast.Constant) and
                matches[0].value == value, f'{name}: wrong {key}')
    for node in ast.walk(tree):
        at = f"{name}:{getattr(node, 'lineno', 0)}"
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            require(node in tree.body and not getattr(node, 'level', 0), f'{at}: non-top-level import')
            for alias in node.names:
                module = node.module if isinstance(node, ast.ImportFrom) else alias.name
                require(module in MODULES and alias.name not in DENIED and
                        not alias.name.startswith('_') and alias.name != '*', f'{at}: unapproved import')
                if module == 'urllib.parse':
                    require(alias.name in {'unquote', 'urlsplit'}, f'{at}: URL parsing only')
                if module == 'xml.etree.ElementTree':
                    require(alias.name in {module, 'ParseError', 'fromstring'}, f'{at}: XML text only')
        if isinstance(node, (ast.Name, ast.Attribute)):
            key = node.id if isinstance(node, ast.Name) else node.attr
            require(not key.startswith('__') and key not in DENIED and
                    not (key == 'compile' and isinstance(node, ast.Name)), f'{at}: disallowed name {key}')
            if isinstance(node, ast.Attribute) and key == 'parse':
                require(isinstance(node.value, ast.Name) and node.value.id == 'ast', f'{at}: parse from text only')
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
            require(len(node.value) < 4096, f'{at}: oversized literal')


def check_guide(guide, name):
    head = re.match(r'\A---\nname: ([a-z0-9-]+)\ndescription: ("[^\n]+")\nlicense: MIT\n'
                    r'compatibility: Requires Python 3\.11 or newer\.\n---\n', guide)
    require(head and head[1] == name, f'{name}: invalid or unexpected frontmatter')
    description = json.loads(head[2])
    require(40 <= len(description) <= 1024 and not DANGEROUS_TEXT.search(description),
            f'{name}: review description')
    require(not DANGEROUS_TEXT.search(guide), f'{name}: external or active instruction pattern')
    require(len(guide.splitlines()) < 160 and guide[head.end():].lstrip().startswith('# '),
            f'{name}: expected a concise guide with a heading')
    for phrase in ('python3 -I -B -S scripts/check.py', '--demo', '--fixed', '--json'):
        require(phrase in guide, f'{name}: document {phrase}')


def metadata(item):
    fields = [('display_name', 'title'), ('short_description', 'summary'), ('default_prompt', 'prompt')]
    return 'interface:\n' + ''.join(f'  {key}: {json.dumps(item[field], ensure_ascii=False)}\n'
                                    for key, field in fields)


def manifests(version):
    description = 'Review API, package, data, web and CI changes with read-only, local Python checks.'
    plugin = {'name': 'before-merge', 'description': description, 'version': version,
              'author': {'name': 'FMsongX2'}, 'homepage': 'https://fmsongx2.github.io/before-merge-skills/',
              'repository': REPO, 'license': 'MIT'}
    codex = {**plugin, 'skills': './skills/', 'interface': {
        'displayName': 'Before Merge Skills', 'shortDescription': 'Read-only checks on local files',
        'longDescription': description, 'developerName': 'FMsongX2', 'category': 'Productivity',
        'capabilities': ['Interactive', 'Read'], 'defaultPrompt': ['Review the two supplied artifacts before merge.']}}
    listing = {k: plugin[k] for k in ('name', 'description', 'version')}
    return {
        '.claude-plugin/plugin.json': plugin,
        '.claude-plugin/marketplace.json': {
            'name': 'before-merge-skills', 'description': description, 'owner': plugin['author'],
            'plugins': [{**listing, 'source': './'}]},
        '.codex-plugin/plugin.json': codex,
        '.agents/plugins/marketplace.json': {
            'name': 'before-merge-skills', 'interface': {'displayName': 'Before Merge Skills'},
            'plugins': [{**listing, 'source': {'source': 'local', 'path': './'},
                         'policy': {'installation': 'AVAILABLE', 'authentication': 'ON_INSTALL'},
                         'category': 'Productivity'}]},
    }


def generated(path, expected, sync):
    if sync:
        if path.exists() or path.is_symlink():
            if text(path) == expected:
                return
        path.write_bytes(expected.encode())
    else:
        require(text(path) == expected, f'Unexpected or stale generated content: {path}')


def check(root, sync=False):
    # Only this trusted file's own templates define the executable footer.
    require(not sync or root == ROOT, 'Do not regenerate an untrusted candidate')
    allowed = {'.git', '.github', '.work', '.gitignore', '.gitattributes', '.claude-plugin',
               '.agents', '.codex-plugin', 'tools', 'tests', 'dist', 'site', 'LICENSE', 'README.md',
               'README.ko.md', 'SECURITY.md', 'catalog.json', 'skills.lock.json', 'skills'}
    require(entries(root) <= allowed, 'Unexpected top-level entries; inspect the installation surface')
    catalog = json.loads(text(root / 'catalog.json'), object_pairs_hook=unique)
    version = catalog['version']
    require(re.fullmatch(r'\d+\.\d+\.\d+', version), 'Expected a release version')
    license_text = text(ROOT / 'LICENSE')
    require(text(root / 'LICENSE') == license_text, 'Review license change separately')
    names = {item['name'] for item in catalog['skills']}
    require(0 < len(names) == len(catalog['skills']) <= 100, 'Duplicate or empty catalog')
    require(entries(root / 'skills') == names, 'Unexpected or missing skill directories')
    hashes = {}
    for item in catalog['skills']:
        name, ext = item['name'], item['ext']
        require(re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', name) and len(name) <= 64, 'Invalid skill ID')
        require(ext in {'json', 'csv', 'xml', 'env', 'py', 'txt'}, f'{name}: unexpected extension')
        require(25 <= len(item['summary']) <= 64 and item['prompt'].startswith('Use $' + name + ' '),
                f'{name}: incorrect selector metadata')
        require(not DANGEROUS_TEXT.search(metadata(item)), f'{name}: review selector text')
        folder = directory(root / 'skills' / name)
        require(entries(folder) <= {'SKILL.md', 'scripts', 'examples', 'agents', 'LICENSE'},
                f'{name}: unexpected package files')
        require(entries(folder / 'scripts') == {'check.py'}, f'{name}: unexpected scripts')
        labels = ['after', 'fixed'] if name == 'skill-inspect' else ['before', 'after', 'fixed']
        files = {f'{label}.{ext}' for label in labels}
        require(entries(folder / 'examples') == files, f'{name}: unexpected examples')
        for file in files:
            sample = text(folder / 'examples' / file, 16384)
            if ext == 'py':
                check_fixture(sample, name)
            if ext == 'json':
                json.loads(sample, object_pairs_hook=unique)
        check_guide(text(folder / 'SKILL.md', 24000), name)
        script = folder / 'scripts/check.py'
        logic = text(script).partition(MARK)[0].rstrip() + '\n\n\n'
        check_code(logic, name, ext)
        mode = 'tree' if name == 'skill-inspect' else 'pair'
        runner = text(ROOT / 'tools/common.py.inc') + '\n\n' + text(ROOT / f'tools/{mode}.py.inc')
        generated(script, logic + runner, sync)
        if sync:
            (folder / 'agents').mkdir(exist_ok=True)
        require(entries(folder / 'agents') <= {'openai.yaml'}, f'{name}: unexpected agent configuration')
        generated(folder / 'agents/openai.yaml', metadata(item), sync)
        generated(folder / 'LICENSE', license_text, sync)
        for rel in ['SKILL.md', 'LICENSE', 'agents/openai.yaml', 'scripts/check.py',
                    *[f'examples/{f}' for f in sorted(files)]]:
            hashes[f'skills/{name}/{rel}'] = sha256(text(folder / rel).encode()).hexdigest()
    require(entries(root / '.agents') == {'plugins'}, 'Unexpected Codex directories')
    plugins = manifests(version)
    for folder in {Path(p).parent for p in plugins}:
        expected = {Path(p).name for p in plugins if Path(p).parent == folder}
        require(entries(root / folder) <= expected, f'Unexpected content in {folder}')
    for path, data in plugins.items():
        generated(root / path, dump(data), sync)
        hashes[path] = sha256(dump(data).encode()).hexdigest()
    hashes['catalog.json'] = sha256(text(root / 'catalog.json').encode()).hexdigest()
    lock = {'version': version, 'sha256': dict(sorted(hashes.items()))}
    generated(root / 'skills.lock.json', dump(lock), sync)
    print(f'{len(names)} skills · {len(hashes)} locked files · static checks passed (not a safety guarantee)')
    return catalog


def check_fixture(source, name):
    tree = ast.parse(source)
    require(all(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) for n in tree.body),
            f'{name}: module-level code in sample')
    methods = {m.name for cls in tree.body if isinstance(cls, ast.ClassDef)
               for m in cls.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for node in ast.walk(tree):
        require(not isinstance(node, (ast.Import, ast.ImportFrom)), f'{name}: import in sample')
        if isinstance(node, ast.Call):
            fn = node.func
            require(isinstance(fn, ast.Attribute) and (fn.attr in {'lower', 'strip'} or
                    (isinstance(fn.value, ast.Name) and fn.value.id == 'self' and fn.attr in methods)),
                    f'{name}: unexpected call in demonstration module')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--root', type=Path, default=ROOT, help='source tree to inspect as data')
    scope.add_argument('--sync', action='store_true', help='refresh generated files in the trusted source tree')
    args = parser.parse_args()
    try:
        check(args.root.absolute(), args.sync)
    except (OSError, SyntaxError, KeyError, ValueError, TypeError, RecursionError) as exc:
        sys.exit('Review required: ' + ascii(str(exc))[:320])
