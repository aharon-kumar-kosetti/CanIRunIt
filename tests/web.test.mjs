import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { analyze, inspectRepo, parseRepoUrl } from '../docs/app.mjs';

const fixture = async name => readFile(new URL(`./web-fixtures/${name}`, import.meta.url), 'utf8');

test('accepts only a plain public GitHub owner and repository URL', () => {
  assert.deepEqual(parseRepoUrl('https://github.com/pallets/flask.git'), { owner: 'pallets', repo: 'flask' });
  for (const url of [
    'http://github.com/a/b', 'https://github.com.evil/a/b', 'https://user@github.com/a/b',
    'https://github.com/a/b/tree/main', 'https://github.com/a/b?token=nope',
    'https://github.com/a/%2e%2e', 'https://github.com/a/b#fragment',
    'https://github.com:444/a/b', 'https://github.com/a/.git',
  ]) assert.throws(() => parseRepoUrl(url), Error, url);
});

test('extracts declared engines, Python range, package manager and service signals', async () => {
  const files = {
    'package.json': { state: 'read', text: await fixture('package.json') },
    'pyproject.toml': { state: 'read', text: await fixture('pyproject.toml') },
    'compose.yaml': { state: 'read', text: await fixture('compose.yaml') },
    '.env.example': { state: 'read', text: 'SUPABASE_URL=private\nDATABASE_URL=secret' },
    'package-lock.json': { state: 'listed' },
    'requirements.txt': { state: 'missing' },
    Dockerfile: { state: 'missing' },
  };
  const result = analyze(files);
  assert.equal(result.hasNode, true);
  assert.equal(result.hasPython, true);
  assert.match(result.signals.map(s => s.text).join('\n'), /Node\.js \^20/);
  assert.match(result.signals.map(s => s.text).join('\n'), /Python >=3\.11,<3\.14/);
  assert.match(result.signals.map(s => s.text).join('\n'), /Supabase/);
  assert.doesNotMatch(result.signals.map(s => s.text).join('\n'), /super-secret/);
});

test('keeps missing, oversized and unreadable evidence distinct', async () => {
  const result = analyze({
    'package.json': { state: 'oversized' },
    'pyproject.toml': { state: 'unreadable', reason: 'timeout' },
    'requirements.txt': { state: 'missing' },
    Dockerfile: { state: 'missing' }, 'compose.yaml': { state: 'missing' },
    'docker-compose.yml': { state: 'missing' }, '.env.example': { state: 'missing' },
  });
  const lines = result.signals.map(s => s.text).join('\n');
  assert.match(lines, /exceeds the 256 KiB read limit/);
  assert.match(lines, /could not be read \(timeout\)/);
  assert.match(lines, /pyproject\.toml was present but its supported/);
});

test('reports unsupported manifests and incomplete runtime expectations as unknown', () => {
  const result = analyze({
    'package.json': { state: 'read', text: '{"name":"x","engines":{"node":"latest"}}' },
    'pyproject.toml': { state: 'missing' }, 'requirements.txt': { state: 'missing' },
    Dockerfile: { state: 'missing' }, 'compose.yaml': { state: 'missing' },
    'docker-compose.yml': { state: 'missing' }, '.env.example': { state: 'missing' },
  });
  assert.ok(result.signals.some(s => s.level === 'declared' && s.text.includes('Node.js latest')));
  assert.ok(result.signals.some(s => s.level === 'unknown' && s.text.includes('lockfile')));
});

test('uses bounded GitHub API calls and handles public rate limits', async () => {
  const calls = [];
  const fakeFetch = async (url, options) => {
    calls.push({ url: String(url), options });
    if (url.endsWith('/repos/a/b')) return new Response(JSON.stringify({ private: false, default_branch: 'release/v1', name: 'b' }), { status: 200 });
    if (url.includes('/contents?ref=')) return new Response(JSON.stringify([
      { name: 'package.json', type: 'file', size: 25 },
      { name: '.env.example', type: 'file', size: 45 },
    ]), { status: 200 });
    if (url.includes('/.env.example?')) return new Response('SAMPLE_SECRET=secret-value\nDATABASE_URL=postgres-secret', { status: 200 });
    return new Response(await fixture('package.json'), { status: 200 });
  };
  const result = await inspectRepo({ owner: 'a', repo: 'b' }, fakeFetch);
  assert.equal(result.branch, 'release/v1');
  assert.equal(result.files['package.json'].state, 'read');
  assert.equal(calls.length, 4);
  assert.equal(result.files['.env.example'].text, 'SAMPLE_SECRET\nDATABASE_URL');
  assert.doesNotMatch(JSON.stringify(result.files), /secret-value|postgres-secret/);
  assert.ok(calls.every(call => call.options.redirect === 'error'));
  assert.ok(calls.every(call => !('Authorization' in call.options.headers)));

  await assert.rejects(inspectRepo({ owner: 'a', repo: 'b' }, async () => new Response('', { status: 429 })), /rate limit/i);
});

test('does not render repo text through HTML parsing', async () => {
  const source = await readFile(new URL('../docs/app.mjs', import.meta.url), 'utf8');
  assert.doesNotMatch(source, /\.innerHTML\s*=/);
  assert.match(source, /textContent/);
});

test('offers only setup commands supported by a lockfile and declared scripts', async () => {
  const result = analyze({
    'package.json': { state: 'read', text: '{"packageManager":"pnpm@9.0.0","scripts":{"dev":"vite --host 0.0.0.0","test":"vitest"}}' },
    'package-lock.json': { state: 'missing' }, 'pnpm-lock.yaml': { state: 'listed' }, 'yarn.lock': { state: 'missing' },
    'pyproject.toml': { state: 'missing' }, 'requirements.txt': { state: 'missing' },
    Dockerfile: { state: 'missing' }, 'compose.yaml': { state: 'missing' },
    'docker-compose.yml': { state: 'missing' }, '.env.example': { state: 'missing' }, 'README.md': { state: 'missing' },
  });
  assert.ok(result.steps.some(step => step.includes('pnpm install --frozen-lockfile')));
  assert.ok(result.steps.some(step => step.includes('pnpm run dev')));
  assert.ok(!result.steps.some(step => step.includes('test')));
});
test('does not suggest installs when package manager conflicts with lockfile', () => {
  const result = analyze({
    'package.json': { state: 'read', text: '{"packageManager":"pnpm@9","scripts":{"start":"server"}}' },
    'package-lock.json': { state: 'listed' }, 'pnpm-lock.yaml': { state: 'missing' }, 'yarn.lock': { state: 'missing' },
    'pyproject.toml': { state: 'missing' }, 'requirements.txt': { state: 'missing' },
    Dockerfile: { state: 'missing' }, 'compose.yaml': { state: 'missing' }, 'compose.yml': { state: 'missing' },
    'docker-compose.yml': { state: 'missing' }, 'docker-compose.yaml': { state: 'missing' }, '.env.example': { state: 'missing' }, 'README.md': { state: 'missing' },
  });
  assert.ok(result.signals.some(signal => signal.level === 'warn' && signal.text.includes('names pnpm')));
  assert.ok(result.steps.some(step => step.includes('No install command suggested')));
  assert.ok(result.steps.some(step => step.includes('pnpm run start')));
});

test('bounds a manifest body even when GitHub omits an oversized listing size', async () => {
  const fakeFetch = async url => {
    if (url.endsWith('/repos/a/b')) return new Response(JSON.stringify({ private: false, default_branch: 'main' }), { status: 200 });
    if (url.includes('/contents?ref=')) return new Response(JSON.stringify([{ name: 'package.json', type: 'file', size: 10 }]), { status: 200 });
    return new Response('x'.repeat(300 * 1024), { status: 200 });
  };
  const result = await inspectRepo({ owner: 'a', repo: 'b' }, fakeFetch);
  assert.equal(result.files['package.json'].state, 'unreadable');
  assert.match(result.files['package.json'].reason, /exceeds the read limit/);
});

test('malformed package manager and engine fields remain unknown', () => {
  const result = analyze({
    'package.json': { state: 'read', text: '{"packageManager": 42, "engines":{"node":{} }}' },
    'package-lock.json': { state: 'missing' },
    'requirements.txt': { state: 'missing' },
    'pyproject.toml': { state: 'missing' },
  });
  assert.ok(result.signals.some(signal => signal.level === 'unknown' && signal.text.includes('engines.node')));
  assert.ok(result.signals.some(signal => signal.level === 'unknown' && signal.text.includes('packageManager')));
});
