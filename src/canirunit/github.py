import http.client
import json
import os
import re
from urllib.parse import quote, urlsplit

MB = 1024**2
LIMIT = 256 * 1024
COMPOSE = ['compose.yaml', 'compose.yml', 'docker-compose.yml', 'docker-compose.yaml']
FILES = ['package.json', 'pyproject.toml', 'requirements.txt', '.nvmrc',
         '.env.example', 'Dockerfile', *COMPOSE, 'README.md', 'Readme.md', 'README.rst',
         'package-lock.json', 'pnpm-lock.yaml', 'yarn.lock', 'uv.lock', 'poetry.lock']


class Problem(Exception):
    pass


def repository(url: str) -> str:
    match = re.fullmatch(r'https://github\.com/([A-Za-z0-9-]{1,39})/([\w.-]{1,104})/?', url, re.ASCII)
    if not match or match[2].removesuffix('.git') in ('', '.', '..'):
        raise Problem('Use https://github.com/OWNER/REPO without credentials, branch or query.')
    return match[1] + '/' + match[2].removesuffix('.git')


def get(path: str, limit: int = LIMIT) -> str:
    conn = http.client.HTTPSConnection('api.github.com', timeout=12)
    proxy = urlsplit(os.getenv("HTTPS_PROXY", ""))
    if proxy.scheme == "http" and proxy.hostname and proxy.username is None:
        conn = http.client.HTTPSConnection(proxy.hostname, proxy.port or 80, timeout=12)
        conn.set_tunnel("api.github.com", 443)
    try:
        conn.request('GET', path, headers={'User-Agent': 'CanIRunIt/0.1',
                                           'Accept': 'application/vnd.github.raw+json'})
        response = conn.getresponse()
        if response.status in (403, 429):
            raise Problem('GitHub access or rate limit. Retry later without credentials.')
        if response.status != 200:
            raise Problem(f'GitHub HTTP {response.status}. Check public URL or rename.')
        data = response.read(limit + 1)
        if len(data) > limit:
            raise Problem('Response too large.')
        return data.decode('utf8')
    finally:
        conn.close()


def fetch(repo: str) -> tuple[dict[str, str], int | None, list[str]]:
    base = '/repos/' + repo
    meta = json.loads(get(base))
    if meta.get('private') is not False:
        raise Problem('Public visibility unconfirmed.')
    ref = '?ref=' + quote(meta['default_branch'], safe='')
    entries = json.loads(get(base + '/contents' + ref, MB))
    index = {item['name']: item for item in entries if item.get('type') == 'file'}
    notes: list[str] = []
    files: dict[str, str] = {}
    if len(entries) >= 1000:
        notes.append('Root listing possibly incomplete.')
    for name in FILES:
        if name not in index:
            continue
        if index[name]['size'] > LIMIT:
            notes.append(name + ' present, oversized.')
            continue
        try:
            body = get(base + '/contents/' + name + ref)
            if name == '.env.example':
                body = '\n'.join(re.findall(r'(?m)^([A-Z_][A-Z_0-9]*)\s*=', body))
            files[name] = body
        except Problem as error:
            notes.append(name + ' skipped. ' + str(error))
            if 'rate limit' in str(error):
                break
        except (OSError, UnicodeError, http.client.HTTPException):
            notes.append(name + ' unreadable.')
    return files, meta.get('size'), notes
