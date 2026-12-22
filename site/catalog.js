const $ = id => document.getElementById(id);
const repo = 'FMsongX2/before-merge-skills';
const github = `https://github.com/${repo}`;
let version, items, current;
let corrected = false;

function element(tag, text, cls) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

// Align unchanged lines. The assets are short, fixed examples, never uploads.
function lines(original, revised) {
  const a = original.split('\n'), b = revised.split('\n');
  const lengths = Array.from({length: a.length + 1}, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      lengths[i][j] = a[i] === b[j] ? 1 + lengths[i + 1][j + 1] : Math.max(lengths[i + 1][j], lengths[i][j + 1]);
    }
  }
  const left = [], right = [];
  let i = 0, j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      left.push([i + 1, a[i++], '']);
      right.push([j + 1, b[j++], '']);
    } else if (j === b.length || (i < a.length && lengths[i + 1][j] >= lengths[i][j + 1])) {
      left.push([i + 1, a[i++], 'removed']);
    } else {
      right.push([j + 1, b[j++], 'added']);
    }
  }
  return [left, right];
}

function code(id, rows) {
  const view = $(id);
  view.replaceChildren(...rows.map(([number, text, state]) => {
    const line = element('span', '', `line ${state}`);
    const marker = element('span', number);
    marker.setAttribute('aria-hidden', 'true');
    if (state) line.append(element('span', `${state}: `, 'sr'));
    line.append(marker, document.createTextNode(text || ' '));
    return line;
  }));
  view.scrollTop = view.scrollLeft = 0;
}

function showExample() {
  const key = corrected ? 'fixed' : 'demo';
  const result = current.results[key];
  const files = current.examples;
  const candidate = corrected ? files.fixed : files.after;
  $('demo').setAttribute('aria-pressed', String(!corrected));
  $('fixed').setAttribute('aria-pressed', String(corrected));
  $('candidateTitle').textContent = `${corrected ? 'fixed' : 'after'}.${current.ext}`;
  $('baseTitle').textContent = `before.${current.ext}`;
  $('basePanel').hidden = !files.before;
  $('pair').classList.toggle('single', !files.before);
  if (files.before) {
    const [a, b] = lines(files.before, candidate);
    code('before', a);
    code('after', b);
  } else {
    code('after', candidate.split('\n').map((line, i) => [i + 1, line, '']));
  }
  const n = result.findings.length;
  $('report').dataset.state = result.status;
  $('verdict').textContent = n ? `Review · ${n} ${n === 1 ? 'finding' : 'findings'}` : 'Pass · no findings in scope';
  $('exit').textContent = `--${key}  /  exit ${n ? 1 : 0}`;
  $('findings').replaceChildren(...result.findings.map(f => {
    const li = element('li', '');
    li.append(element('code', f.path), element('span', f.message));
    return li;
  }));
  $('findings').hidden = !n;
  $('pass').hidden = Boolean(n);
  $('pass').textContent = current.name === 'skill-inspect' ? 'No rule matched the corrected text. This does not certify a skill as safe.' : 'No rule matched this revision. Review the guide for what the checker does not test.';
}

function updateCommand() {
  const target = $('agent').value;
  const flags = target === 'both' ? '-a claude-code -a codex' : `-a ${target}`;
  $('cmd').textContent = `npx skills@1.12.1 add ${repo}@v${version} --skill ${current.name} ${flags}`;
  $('copied').textContent = '';
}

function selectSkill(item) {
  current = item;
  corrected = false;
  $('choose').value = item.name;
  $('title').textContent = item.title;
  $('summary').textContent = item.summary + '.';
  $('kind').textContent = item.input;
  $('prompt').textContent = item.prompt;
  document.title = `${item.title} · Before Merge Skills`;
  const root = `${github}/blob/v${version}/skills/${item.name}`;
  $('source').href = root + '/SKILL.md';
  $('zip').href = `${github}/releases/download/v${version}/${item.name}.zip`;
  $('digest').textContent = item.sha256;
  $('access').textContent = item.name === 'skill-inspect' ? 'Reads the selected directory or file. No network or file writes.' : 'Reads the two supplied files. No network or file writes.';
  $('files').replaceChildren(...Object.keys(item.files).map(path => {
    const li = element('li', '');
    const link = element('a', path);
    link.href = `${root}/${path}`;
    li.append(link);
    return li;
  }));
  document.querySelector('details').open = false;
  for (const link of $('list').querySelectorAll('a')) {
    if (link.hash === `#${item.name}`) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  showExample();
  updateCommand();
}

function filterList() {
  const query = $('search').value.trim().toLowerCase();
  const filtered = items.filter(item => [item.name, item.title, item.group, item.summary, item.input, item.prompt]
    .some(value => value.toLowerCase().includes(query)));
  $('list').replaceChildren(...filtered.map(item => {
    const link = element('a', item.title);
    link.href = '#' + item.name;
    link.append(element('small', item.group));
    if (item === current) link.setAttribute('aria-current', 'page');
    return link;
  }));
  $('none').hidden = filtered.length !== 0;
  $('matches').textContent = `${filtered.length} skills found`;
}

function readHash() {
  if (location.hash === '#example') return;
  const item = items.find(x => '#' + x.name === location.hash) || items[0];
  selectSkill(item);
}

async function load() {
  const response = await fetch('data.json');
  if (!response.ok) throw new Error('Catalog unavailable');
  ({ version, skills: items } = await response.json());
  $('count').textContent = `${items.length} skills  /  v${version}`;
  $('choose').replaceChildren(...items.map(s => new Option(s.title, s.name)));
  filterList();
  selectSkill(items.find(x => '#' + x.name === location.hash) || items[0]);
  $('catalog').hidden = false;
  $('search').addEventListener('input', filterList);
  $('clear').addEventListener('click', () => { $('search').value = ''; filterList(); $('search').focus(); });
  $('choose').addEventListener('change', () => { location.hash = $('choose').value; });
  $('agent').addEventListener('change', updateCommand);
  $('demo').addEventListener('click', () => { corrected = false; showExample(); });
  $('fixed').addEventListener('click', () => { corrected = true; showExample(); });
  window.addEventListener('hashchange', readHash);
  $('copy').addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText($('cmd').textContent);
      $('copied').textContent = 'Command copied.';
    } catch {
      const range = document.createRange();
      range.selectNodeContents($('cmd'));
      const sel = window.getSelection();
      sel.removeAllRanges(); sel.addRange(range);
      $('copied').textContent = 'Command selected. Copy it using your keyboard.';
    }
  });
}

load().catch(() => {
  $('count').textContent = '';
  $('error').hidden = false;
  $('error').textContent = 'The catalog could not load. Reload this page or open the skills on GitHub.';
});
