# CanIRunIt 0.1.1

Check whether a public GitHub project's declared runtimes fit this computer before cloning.
Experimental MVP. Python 3.11+, Windows or POSIX, standard library only. MIT licensed.

The CLI and Python fixture suite pass on the owner's Windows checkout.
GitHub Actions previously passed package installation, Ruff, Python tests and CLI help on Ubuntu and Windows (Python 3.11 and 3.13). Browser analyzer tests are new in this revision. Treat every profile as
a starting point for manual review.

## Quick start

Install directly from GitHub. Python 3.11+ and Git are required. CanIRunIt is not published on PyPI.

If you already use pipx, this is the quickest setup (with pipx's bin directory on PATH):

```sh
pipx install git+https://github.com/aharon-kumar-kosetti/CanIRunIt.git
canirunit https://github.com/pallets/flask
```

Without pipx, use a virtual environment:

Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install "git+https://github.com/aharon-kumar-kosetti/CanIRunIt.git"
.\.venv\Scripts\canirunit.exe https://github.com/pallets/flask
```

POSIX:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install git+https://github.com/aharon-kumar-kosetti/CanIRunIt.git
canirunit https://github.com/pallets/flask
```

The direct `canirunit URL` form is primary. The earlier `canirunit inspect URL` form remains supported. To remove the package, use `.venv\Scripts\python.exe -m pip uninstall canirunit` in PowerShell or `python -m pip uninstall canirunit` in the activated POSIX environment.
## Run from the extracted directory

Windows PowerShell, without installation, from the trusted source folder.

```powershell
Push-Location .\src
python -m canirunit.cli https://github.com/pallets/flask
Pop-Location
```

For an isolated Windows install, from the extracted root, run the following.
Building may fetch setuptools. No activation or execution-policy changes are needed.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\canirunit.exe https://github.com/expressjs/express
```

Windows discovery assumes a standard C: installation with administrator-controlled
Program Files. It checks nodejs, Docker Desktop and PostgreSQL 12–20 client locations
(highest major first), rejecting reparse points. Other drives, user installs, shims
and custom paths may be unconfirmed. Total RAM uses GlobalMemoryStatusEx. GPU vendor
is unknown on Windows. Windows discovery unit tests use mocks. A native Windows CLI scan of Project-Nexus also completed with partial evidence; the Node minimum remained unknown.

POSIX shell, without installation.

```sh
chmod +x canirunit
export PATH="$PWD:$PATH"
canirunit https://github.com/pallets/flask
canirunit https://github.com/expressjs/express
```

For a clean POSIX install, start in a fresh shell in this directory. Building may fetch setuptools.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
canirunit https://github.com/pallets/flask
```

Actual excerpt from the cloud test host (transcripts with machine details removed in examples/).

```text
WARN uv.lock present, oversized.
Read | pyproject.toml, README.md
MATCH python >=3.11 from pyproject.toml requires-python
```

Flask's declared range matches this interpreter. Check the skipped lock and the project's
development instructions before installing anything. Express produced this warning.

```text
WARN unconfirmed on trusted paths node >= 18 from package.json engines.node
```

Run `node --version` in your intended shell. A version manager may supply Node outside
the scanner's system paths.

| Exit | Meaning |
| --- | --- |
| 0 | Supported stack, no confirmed declared runtime mismatch. Warnings can remain. |
| 1 | Host version outside a supported declared range. Docker may still work. |
| 2 | Usage, network, metadata, parsing or system failure. Check URL and retry later for limits. |
| 3 | Insufficient readable root files to identify a supported stack. |

## What the evidence means

- Numeric comparisons, Python comma intersections, Node space intersections, caret, tilde and OR
  ranges only. Complex syntax may be unknown. An engines conflict is a declared mismatch,
  not proof that execution fails. A .nvmrc preference only generates a warning.
- PostgreSQL drivers plus DATABASE_URL suggest a hosted option. Verify actual wiring,
  extensions, TLS, data handling and migrations. Supabase signals suppress substitution.
  Ollama and OpenAI signals are independent. No endpoint interchangeability is assumed.
- Docker files may describe development services alone. Compose parsing only recognizes
  simple Postgres image lines. Review scripts, compose includes and dependency sources
  before running any suggested command in a trusted checkout.
- MiB ranges are planning assumptions, uncalibrated. Per stack allow 50–2000 for packages,
  100–500 for a new runtime and 50–1500 for cache. Selected ML dependencies add up to
  8000. The free-space warning sums the upper native estimates including fresh runtimes.
  Container and model ranges are separate scenarios. History can distort the GitHub size
  proxy. Database growth, LFS, layers and model quantization can dominate actual usage.
- Root files only. The branch can change between requests. No transitive resolution,
  monorepo traversal, service checks, migration execution or application launch. Other
  than npm entry counts, locks mainly indicate the tooling in use. Hardware totals may
  exceed container quotas. GPU vendor detection uses Linux DRM where available.

## Trust boundary and development

`cli.py` validates input through `github.py`, which reads public GitHub API metadata,
a root listing (1 MiB) and allowlisted files (256 KiB each) on the encoded default
branch. No redirects, tokens, clone, instructions from fetched files or inference calls.
12-second socket timeout and 60-second overall deadline. An unauthenticated HTTP
CONNECT proxy via HTTPS_PROXY is supported. GitHub sees the public repository request
and network origin. Machine details stay local. Only key names survive .env.example parsing.

`host.py` probes trusted system Node, Docker and psql binaries with fixed --version
arguments, a temporary working directory, restricted environment and two-second limits.
Python is the running interpreter. User shims and daemon status are outside scope.
`versions.py` compares numeric constraints. `report.py` maps evidence to scenarios.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m tabnanny src tests
ruff check src tests canirunit
```

Ruff is a development-only check. The included CI workflow exercises installation and
offline tests. Run the two live examples manually to avoid rate-dependent CI failures.

## Web version

**[Open the live CanIRunIt web analyzer](https://aharon-kumar-kosetti.github.io/CanIRunIt/)**

The static browser app is in `docs/`. It reads public repository details and a small set of root files through GitHub REST API CORS, which GitHub documents at [Using CORS](https://docs.github.com/en/rest/using-the-rest-api/using-cors-and-jsonp-to-make-cross-origin-requests). It does not inspect this computer, clone or run repository code, accept credentials, or call an inference service. A browser result is not a local compatibility guarantee.

To publish the web view with GitHub Pages, open repository Settings, choose Pages, then select Deploy from a branch, `main`, and `/docs`. No build step or paid service is needed. Preview it locally with `python -m http.server 8000 --directory docs` and open `http://localhost:8000`.

The Node built-in tests run with `node --test tests/web.test.mjs`. GitHub Actions checks them separately from the Python suite.
## Positioning and release checks

[npm doctor](https://docs.npmjs.com/cli/commands/npm-doctor/) checks local npm health.
[Dev containers](https://docs.github.com/en/codespaces/setting-up-your-project-for-codespaces/adding-a-dev-container-configuration/introduction-to-dev-containers)
describe a configured environment. CanIRunIt compares a public project's evidence with
the current machine before checkout and separates storage and service choices.

Exact canirunit registry lookups on [PyPI](https://pypi.org/pypi/canirunit/json) and
[npm](https://registry.npmjs.org/canirunit) returned HTTP 404 during this check.
[Can You RUN It](https://prod.cyri.systemrequirementslab.com/support/) is a similar
existing brand. [InnoGames](https://github.com/innogames/canirunit) also uses the name.
Name and trademark clearance remain open. Recheck before release.
The private package classifier is intentional.
