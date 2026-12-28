import platform
import json
import re
import tomllib

from .github import COMPOSE
from .versions import compare


def report(files: dict[str, str], size: int | None, notes: list[str],
           tools: dict[str, str | None], free: int) -> int:
    print('Tools | ' + '  '.join(k + ' ' + (v or 'unconfirmed') for k, v in tools.items()))
    for note in notes:
        print('WARN', note)
    print('Read |', ', '.join(files) or 'no supported root files')
    node = 'package.json' in files
    python = 'pyproject.toml' in files or 'requirements.txt' in files
    pkg = json.loads(files.get('package.json', '{}'))
    project = tomllib.loads(files.get('pyproject.toml', '')).get('project', {})
    deps = set(pkg.get('dependencies', {})) | set(pkg.get('devDependencies', {}))
    for line in [*project.get('dependencies', []), *files.get('requirements.txt', '').splitlines()]:
        match = re.match(r'\s*([\w.-]+)', line)
        if match:
            deps.add(match[1].lower())
    blocked = check_versions(files, tools, pkg, project)
    compose = next((name for name in COMPOSE if name in files), None)
    docker = compose or 'Dockerfile' in files
    env = set(files.get('.env.example', '').splitlines())
    supa = any('supabase' in d for d in deps) or any('SUPABASE' in key for key in env)
    pg = bool(deps & {'pg', 'postgres', 'psycopg', 'psycopg2', 'psycopg2-binary', 'asyncpg'})
    pg_service = bool(re.search(r'(?m)^\s*image:\s*["\x27]?postgres(?:[:@\s]|$)', files.get(compose, '')))
    local = 'ollama' in deps or 'OLLAMA_HOST' in env
    remote = 'openai' in deps and bool({'OPENAI_BASE_URL', 'OPENAI_API_KEY'} & env)
    disk(size, free, int(node) + int(python), bool(docker), deps, local)
    stacks = node or python
    show_profiles(files, tools, pkg, blocked, compose)
    show_services(tools, supa, pg, pg_service, env, local, remote)
    if any('postgres' in body.lower() or 'cuda' in body.lower()
           for name, body in files.items() if name.lower().startswith('readme')):
        print('UNKNOWN README mentions PostgreSQL or CUDA. Check optional features manually.')
    print('WARN downloads and hosted services need network. Check costs, credentials and data privacy.')
    if blocked:
        print('Verdict | native version conflict')
        return 1
    if stacks or docker:
        print('Verdict | partial evidence only')
        return 0
    print('Verdict | insufficient evidence')
    return 3


def show_profiles(files: dict, tools: dict, pkg: dict, blocked: bool, compose: str | None) -> None:
    node = 'package.json' in files
    python = 'pyproject.toml' in files or 'requirements.txt' in files
    docker = compose or 'Dockerfile' in files
    print('\nProfiles | review code and scripts first. Commands are suggestions only.')
    if node or python:
        print('Native |', 'resolve declared conflicts first' if blocked else 'candidate, verify prerequisites')
        if node:
            print('  node --version')
            if 'package-lock.json' in files and pkg.get('packageManager', 'npm').split('@')[0] == 'npm':
                print('  Verify npm and lock consistency, then npm ci --ignore-scripts')
                print('  Some packages need reviewed build scripts.')
            elif 'pnpm-lock.yaml' in files:
                print('  Check pnpm --version')
            elif 'yarn.lock' in files:
                print('  Check yarn --version')
            else:
                print('  UNKNOWN package manager or lock consistency')
        if python:
            windows = platform.system() == 'Windows'
            python_cmd = 'python' if windows else 'python3'
            print(f'  {python_cmd} --version then {python_cmd} -m venv .venv with a compatible interpreter')
            if 'requirements.txt' in files:
                interpreter = r'.\.venv\Scripts\python.exe' if windows else '.venv/bin/python'
                print(f'  After reviewing sources and build hooks, {interpreter} -m pip install -r requirements.txt')
    if docker:
        print('Container |', compose or 'Dockerfile', 'may cover only services. Verify daemon and platform.')
        if not tools['docker']:
            print('WARN Docker CLI unconfirmed on trusted paths or unverified')
        if compose:
            print('  docker compose -f', compose, 'config --quiet')
        else:
            print('  docker --version')
        for image in re.findall(r'(?im)^FROM[ \t]+(node|python):([0-9.]{1,15})\b', files.get('Dockerfile', '')):
            print('  Dockerfile base image', ':'.join(image), '(container only)')
    if 'package-lock.json' in files:
        try:
            packages = json.loads(files['package-lock.json']).get('packages')
            if isinstance(packages, dict):
                print('  npm lock entries including root', len(packages))
        except (ValueError, AttributeError, RecursionError):
            print('WARN unreadable npm lock structure')


def show_services(tools: dict, supa: bool, pg: bool, pg_service: bool,
                  env: set[str], local: bool, remote: bool) -> None:
    if supa:
        print('WARN Supabase signal in dependency or example keys. Verify Auth, storage and policies.')
        print('  Generic Postgres alone may be insufficient. Verify Supabase project and credentials.')
    elif pg or pg_service:
        print('Local | Postgres', 'Compose image' if pg_service else 'driver dependency',
              'signal. Verify server, roles, extensions, migrations and backups.')
        if not tools['psql']:
            print('WARN psql client unconfirmed. Server status unknown.')
        if pg and 'DATABASE_URL' in env:
            print('Hybrid | hosted Postgres candidate via DATABASE_URL. Confirm URL wiring, TLS and migrations.')
    if local:
        print('Local model | Ollama dependency or host key. Verify service, model, RAM and VRAM.')
    if remote:
        print('Remote | OpenAI SDK and example keys. Verify endpoint, model and API compatibility.')


def check_versions(files: dict, tools: dict, pkg: dict, project: dict) -> bool:
    node = 'package.json' in files
    python = 'pyproject.toml' in files or 'requirements.txt' in files
    blocked = False
    checks = []
    if node:
        checks.append(('node', pkg.get('engines', {}).get('node'), 'package.json engines.node'))
    if '.nvmrc' in files:
        checks.append(('node', files['.nvmrc'].strip(), '.nvmrc'))
    if python:
        checks.append(('python', project.get('requires-python'), 'pyproject.toml requires-python'
                       if 'pyproject.toml' in files else 'requirements.txt'))
    for tool, spec, origin in checks:
        actual = tools[tool]
        safe = spec and re.fullmatch(r'[0-9.v~^<>=, |]{1,100}', spec)
        result = compare(actual, spec, node=tool == 'node') if safe and actual else None
        hint = origin == '.nvmrc'
        if not actual:
            status = 'WARN unconfirmed on trusted paths'
        elif result is False:
            status = 'WARN preferred version differs' if hint else 'CONFLICT declared range'
            blocked |= not hint
        else:
            status = 'MATCH' if result else 'UNKNOWN'
        print(status, tool, spec if safe else 'unspecified or unsupported', 'from', origin)
    return blocked


def disk(size: int | None, free: int, stacks: int, docker: bool, deps: set[str], local: bool) -> None:
    print('\nDisk planning | MiB |', free, 'free here')
    heavy = bool(deps & {'torch', 'tensorflow', 'transformers'})
    costs = {
        'source': (max(1, size // 2048), max(5, size // 256)) if size else None,
        'dependencies': (50 * stacks, 2000 * stacks + 8000 * heavy) if stacks else None,
        'runtime if missing': (100 * stacks, 500 * stacks) if stacks else None,
        'build/cache': (50 * stacks, 1500 * stacks) if stacks else None,
        'container if used': (500, 8000) if docker else None,
        'model weights if local': (2000, 16000) if local or heavy else None,
    }
    for label, cost in costs.items():
        print(' ', label, f'{cost[0]}-{cost[1]}' if cost else 'unknown / no signal')
    print('Source ~ 0.5-4x GitHub size. Typical small stacks, one image or one 2-16 GB model.')
    print('UNKNOWN actual peak, LFS, database data, memory, GPU and architecture requirements.')
    native = [costs[key] for key in list(costs)[:4] if costs[key]]
    if free < sum(pair[1] for pair in native):
        print('WARN native upper estimate exceeds free space. Check destination volume.')
