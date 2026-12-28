const API = 'https://api.github.com';
const MAX_BODY = 256 * 1024;
const MAX_LIST = 1024 * 1024;
const TIMEOUT = 10_000;
const FILES = [
  'package.json', 'pyproject.toml', 'requirements.txt', 'Dockerfile',
  'compose.yaml', 'compose.yml', 'docker-compose.yml', 'docker-compose.yaml', '.env.example', 'README.md',
];

export function parseRepoUrl(value) {
  let url;
  try {
    url = new URL(value.trim());
  } catch {
    throw new Error('Enter a valid public GitHub repository URL.');
  }
  const parts = url.pathname.split('/').filter(Boolean);
  if (url.protocol !== 'https:' || url.hostname !== 'github.com' || url.port || url.username || url.password ||
      url.search || url.hash || parts.length !== 2 ||
      !/^[A-Za-z0-9-]{1,39}$/.test(parts[0]) ||
      !/^[A-Za-z0-9_.-]{1,100}$/.test(parts[1]) || ['.', '..'].includes(parts[1])) {
    throw new Error('Use https://github.com/OWNER/REPO for a public repository.');
  }
  const repo = parts[1].replace(/\.git$/i, '');
  if (!repo || ['.', '..'].includes(repo)) throw new Error('Enter a valid repository name.');
  return { owner: parts[0], repo };
}

function parsePackage(text) {
  try {
    const value = JSON.parse(text);
    return value && typeof value === 'object' && !Array.isArray(value) ? value : null;
  } catch {
    return null;
  }
}

function pyProject(text) {
  const section = text.match(/^\s*\[project\]\s*([\s\S]*?)(?=^\s*\[|$(?![\s\S]))/m);
  const source = section?.[1] ?? '';
  const requirement = source.match(/^\s*requires-python\s*=\s*["']([^"']{1,100})["']/m)?.[1];
  const dependencies = source.match(/^\s*dependencies\s*=\s*\[([\s\S]*?)\]/m)?.[1] ?? '';
  return { requirement, dependencies: [...dependencies.matchAll(/["']([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?/g)].map(m => m[1].toLowerCase()) };
}

function parseRequirements(text) {
  const deps = [];
  for (const line of text.split(/\r?\n/)) {
    const value = line.trim();
    if (!value || value.startsWith('#') || value.startsWith('-')) continue;
    const name = value.match(/^([A-Za-z0-9_.-]+)/)?.[1];
    if (name) deps.push(name.toLowerCase());
  }
  return deps;
}

export function analyze(files) {
  const signals = [];
  const steps = [];
  const pkg = files['package.json']?.state === 'read' ? parsePackage(files['package.json'].text) : null;
  const py = files['pyproject.toml']?.state === 'read' ? pyProject(files['pyproject.toml'].text) : null;
  const hasPython = Boolean(py || files['requirements.txt']?.state === 'read');
  const deps = new Set([
    ...Object.keys(pkg?.dependencies ?? {}), ...Object.keys(pkg?.devDependencies ?? {}),
    ...(py?.dependencies ?? []),
    ...(files['requirements.txt']?.state === 'read' ? parseRequirements(files['requirements.txt'].text) : []),
  ].map(x => x.toLowerCase()));

  for (const [name, file] of Object.entries(files)) {
    if (file.state === 'unreadable') signals.push({ level: 'unknown', text: `${name} could not be read (${file.reason}).` });
    if (file.state === 'oversized') signals.push({ level: 'unknown', text: `${name} exceeds the ${Math.floor(MAX_BODY / 1024)} KiB read limit.` });
  }
  if (pkg) {
    const engines = typeof pkg.engines?.node === 'string' ? pkg.engines.node : null;
    signals.push(engines
      ? { level: 'declared', text: `Node.js ${engines} is declared in package.json. Browser view cannot check your installed version.` }
      : { level: 'unknown', text: 'package.json has no engines.node declaration.' });
    const manager = typeof pkg.packageManager === 'string' ? pkg.packageManager.split('@')[0] : null;
    const lockName = ['package-lock.json', 'pnpm-lock.yaml', 'yarn.lock'].find(name => files[name]?.state === 'listed');
    const lockManager = lockName === 'package-lock.json' ? 'npm' : lockName === 'pnpm-lock.yaml' ? 'pnpm' : lockName === 'yarn.lock' ? 'yarn' : null;
    const managerConflict = manager && lockManager && manager !== lockManager;
    if (managerConflict) signals.push({ level: 'warn', text: `package.json names ${manager}, but ${lockName} suggests ${lockManager}. Resolve this before installing.` });
    else if (manager) signals.push({ level: 'declared', text: `Package manager declared: ${manager}.` });
    else if (lockName) signals.push({ level: 'declared', text: `${lockName} suggests ${lockManager}; verify the project's instructions.` });
    else signals.push({ level: 'unknown', text: 'No supported JavaScript lockfile or packageManager field was found.' });
    steps.push('Check Node.js locally with node --version. Review repository scripts before running them.');
    const effectiveManager = manager ?? lockManager;
    const install = managerConflict ? null : lockManager === 'npm' ? 'npm ci' : lockManager === 'pnpm' ? 'pnpm install --frozen-lockfile' : lockManager === 'yarn' ? 'yarn install --frozen-lockfile' : null;
    if (install) steps.push(`Install from the detected lockfile with ${install} after reviewing lifecycle scripts.`);
    else if (managerConflict) steps.push('No install command suggested because package.json and the lockfile disagree.');
    else if (manager) steps.push(`package.json declares ${manager}; check its install instructions because no supported lockfile was found.`);
    for (const script of ['dev', 'start', 'build']) {
      if (typeof pkg.scripts?.[script] === 'string') {
        const command = effectiveManager === 'pnpm' ? `pnpm run ${script}` : effectiveManager === 'yarn' ? `yarn ${script}` : `npm run ${script}`;
        steps.push(`package.json declares a ${script} script. Suggested command after review: ${command}.`);
      }
    }
  } else if (files['package.json']?.state === 'missing') {
    if (!hasPython) signals.push({ level: 'unknown', text: 'No package.json was found. JavaScript tooling is unknown.' });
  } else {
    signals.push({ level: 'unknown', text: 'package.json was present but invalid or unreadable. Node requirements are unknown.' });
  }
  if (py) {
    signals.push(py.requirement
      ? { level: 'declared', text: `Python ${py.requirement} is declared in pyproject.toml. Browser view cannot check your installed version.` }
      : { level: 'unknown', text: 'pyproject.toml has no supported [project] requires-python declaration.' });
    steps.push('Check Python locally with python --version and compare it with the project declaration.');
    if (files['requirements.txt']?.state === 'read') steps.push('After reviewing dependency sources and build hooks, install declared requirements with python -m pip install -r requirements.txt.');
    else if (py.requirement) steps.push('After reviewing the project build configuration and dependencies, install the project with python -m pip install .');
  } else if (['oversized', 'unreadable'].includes(files['pyproject.toml']?.state)) {
    signals.push({ level: 'unknown', text: 'pyproject.toml was present but its supported [project] declaration could not be read.' });
  } else if (files['pyproject.toml']?.state === 'missing' && files['requirements.txt']?.state === 'missing') {
    signals.push({ level: 'unknown', text: 'No Python project manifest or requirements file was found.' });
  }
  if (files['requirements.txt']?.state === 'read') {
    signals.push({ level: 'declared', text: `requirements.txt lists ${parseRequirements(files['requirements.txt'].text).length} direct requirement lines. Transitive packages and Python version are unknown.` });
    if (!py) steps.push('Review requirements.txt and project instructions. It does not declare a Python version.');
  }
  const compose = ['compose.yaml', 'compose.yml', 'docker-compose.yml', 'docker-compose.yaml'].find(name => files[name]?.state === 'read');
  if (compose || files.Dockerfile?.state === 'read') {
    signals.push({ level: 'declared', text: `Container configuration found${compose ? ` (${compose})` : ''}${files.Dockerfile?.state === 'read' ? ' (Dockerfile)' : ''}. The browser does not validate images, build steps, or Docker availability.` });
    steps.push('If you plan to use the container setup, review its configuration and check Docker locally.');
  } else {
    signals.push({ level: 'unknown', text: 'No supported root Docker or Compose file was found.' });
  }
  const envKeys = files['.env.example']?.state === 'read' ? files['.env.example'].text.match(/^\s*([A-Z][A-Z0-9_]*)/gm)?.map(x => x.trim()) ?? [] : [];
  const supabase = [...deps].some(x => x.includes('supabase')) || envKeys.some(x => x.startsWith('SUPABASE_'));
  const postgres = [...deps].some(x => ['pg', 'postgres', 'psycopg', 'psycopg2', 'psycopg2-binary', 'asyncpg'].includes(x)) ||
    Boolean(compose && /^\s*image:\s*["']?postgres(?:[:@\s]|$)/m.test(files[compose].text));
  if (supabase) signals.push({ level: 'declared', text: 'Supabase dependency or example key detected. Auth and storage may need Supabase services; generic Postgres may not replace them.' });
  else if (postgres) signals.push({ level: 'declared', text: 'PostgreSQL driver or service signal found. Server, extensions, migrations, and hosted URL compatibility are unknown.' });
  else signals.push({ level: 'unknown', text: 'No supported PostgreSQL or Supabase signal found in the small root-file allowlist.' });
  if (files['.env.example']?.state === 'read') signals.push({ level: 'declared', text: `Read environment variable names only (${envKeys.length}). Example values are discarded.` });
  return { signals, steps, hasNode: Boolean(pkg), hasPython, dependencies: [...deps] };
}

async function boundedText(response, limit) {
  if (!response.ok) {
    if (response.status === 403 || response.status === 429) throw new Error('GitHub rate limit or access restriction. Try again later. No token was sent.');
    if (response.status === 404) throw new Error('Repository or requested public file was not found.');
    throw new Error(`GitHub returned HTTP ${response.status}.`);
  }
  const declared = Number(response.headers.get('content-length'));
  if (declared > limit) throw new Error('GitHub response exceeds the read limit.');
  if (!response.body?.getReader) {
    const text = await response.text();
    if (new TextEncoder().encode(text).byteLength > limit) throw new Error('GitHub response exceeds the read limit.');
    return text;
  }
  const reader = response.body.getReader();
  const chunks = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > limit) {
      await reader.cancel();
      throw new Error('GitHub response exceeds the read limit.');
    }
    chunks.push(value);
  }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  return new TextDecoder().decode(bytes);
}

export async function inspectRepo(repo, fetchImpl = fetch) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT);
  const request = async (path, limit, accept = 'application/vnd.github+json') => {
    const response = await fetchImpl(`${API}${path}`, {
      headers: { Accept: accept, 'X-GitHub-Api-Version': '2022-11-28' },
      redirect: 'error', signal: controller.signal,
    });
    return boundedText(response, limit);
  };
  try {
    const base = `/repos/${encodeURIComponent(repo.owner)}/${encodeURIComponent(repo.repo)}`;
    const metadata = JSON.parse(await request(base, MAX_BODY));
    if (metadata.private !== false) throw new Error('Repository visibility could not be confirmed as public.');
    const branch = metadata.default_branch;
    if (typeof branch !== 'string' || !branch || branch.length > 255) throw new Error('GitHub did not return a usable default branch.');
    const listing = JSON.parse(await request(`${base}/contents?ref=${encodeURIComponent(branch)}`, MAX_LIST));
    if (!Array.isArray(listing)) throw new Error('The repository root listing is unavailable or not a directory.');
    const byName = new Map(listing.filter(entry => entry?.type === 'file').map(entry => [entry.name, entry]));
    const states = Object.fromEntries([...FILES, 'package-lock.json', 'pnpm-lock.yaml', 'yarn.lock'].map(name => {
      const entry = byName.get(name);
      return [name, !entry ? { state: 'missing' } : !FILES.includes(name) ? { state: 'listed' } : entry.size > MAX_BODY ? { state: 'oversized' } : { state: 'pending' }];
    }));
    const selected = FILES.filter(name => states[name].state === 'pending');
    await Promise.all(selected.map(async name => {
      try {
        let text = await request(`${base}/contents/${encodeURIComponent(name)}?ref=${encodeURIComponent(branch)}`, MAX_BODY, 'application/vnd.github.raw+json');
        if (name === '.env.example') text = (text.match(/^\s*[A-Z][A-Z0-9_]*\s*=/gm) ?? []).map(line => line.trim().split('=')[0]).join('\n');
        states[name] = { state: 'read', text };
      } catch (error) {
        const message = error.name === 'AbortError' ? 'request timed out' : error.message;
        states[name] = { state: 'unreadable', reason: message };
      }
    }));
    return { metadata, branch, files: states, analysis: analyze(states) };
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('GitHub took too long to respond. Try again.');
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function sourceUrl(repo, branch, name) {
  const branchPath = branch.split('/').map(encodeURIComponent).join('/');
  return `https://github.com/${encodeURIComponent(repo.owner)}/${encodeURIComponent(repo.repo)}/blob/${branchPath}/${encodeURIComponent(name)}`;
}

function render(data, repo) {
  const report = document.querySelector('#report');
  report.replaceChildren();
  const card = el('article', 'report-card');
  const head = el('header', 'repo-head');
  const summary = el('div');
  summary.append(el('div', 'repo-owner', `${repo.owner} /`), el('h2', 'repo-title', data.metadata.name || repo.repo));
  if (data.metadata.description) summary.append(el('p', 'repo-desc', data.metadata.description));
  const link = el('a', 'source-link repo-link', 'Open repository ↗');
  link.href = `https://github.com/${encodeURIComponent(repo.owner)}/${encodeURIComponent(repo.repo)}`;
  link.target = '_blank'; link.rel = 'noreferrer';
  head.append(summary, link);
  card.append(head);
  const stats = el('div', 'stats');
  for (const value of [`Default branch: ${data.branch}`, `★ ${data.metadata.stargazers_count ?? '?'}`, `Forks: ${data.metadata.forks_count ?? '?'}`, `Updated: ${data.metadata.updated_at?.slice(0, 10) ?? 'unknown'}`, `GitHub size: ${data.metadata.size ?? '?'} KB`]) stats.append(el('span', 'pill', value));
  card.append(stats);
  const analysis = data.analysis;
  card.append(section('Detected signals', analysis.signals.map(signal => {
    const row = el('div', 'signal');
    row.append(el('span', `badge ${signal.level === 'unknown' ? 'unknown' : signal.level === 'warn' ? 'warn' : ''}`, signal.level.toUpperCase()));
    const text = el('span', '', signal.text);
    const filename = FILES.find(name => signal.text.includes(name));
    if (filename && data.files[filename]?.state === 'read') {
      const anchor = el('a', '', ` ${filename}`);
      anchor.href = sourceUrl(repo, data.branch, filename); anchor.target = '_blank'; anchor.rel = 'noreferrer'; text.append(anchor);
    }
    row.append(text);
    return row;
  })));
  card.append(section('What to check next', analysis.steps.length ? analysis.steps.map(step => el('li', '', step)) : [el('li', '', 'No supported project runtime declaration was found. Review the repository README and setup files.')], true));
  const boundary = el('p', 'report-note', 'This is repository-only evidence. It does not mean the project fits your computer. The CLI checks local tools and hardware.');
  card.append(boundary);
  report.append(card);
}

function section(title, items, ordered = false) {
  const block = el('section', 'section');
  block.append(el('h2', '', title));
  if (ordered) {
    const list = el('ol', 'setup-list');
    for (const item of items) list.append(item);
    block.append(list);
  } else {
    const list = el('div', 'signal-list');
    for (const item of items) list.append(item);
    block.append(list);
  }
  return block;
}

if (typeof document !== 'undefined') {
  const form = document.querySelector('#inspect-form');
  const input = document.querySelector('#repo-url');
  const button = document.querySelector('#inspect-button');
  const status = document.querySelector('#status');
  form.addEventListener('submit', async event => {
    event.preventDefault();
    status.className = 'status'; status.textContent = ''; document.querySelector('#report').replaceChildren();
    let repo;
    try { repo = parseRepoUrl(input.value); }
    catch (error) { status.className = 'status error'; status.textContent = error.message; input.focus(); return; }
    button.disabled = true; status.textContent = 'Reading public repository metadata and selected root files…';
    try {
      const data = await inspectRepo(repo);
      render(data, repo);
      status.textContent = 'Inspection complete. Review unknowns and source files before choosing a setup.';
    } catch (error) {
      status.className = 'status error'; status.textContent = error.message || 'Inspection failed. Check your connection and try again.';
    } finally { button.disabled = false; }
  });
}
