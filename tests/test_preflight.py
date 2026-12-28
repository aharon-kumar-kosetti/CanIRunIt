import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from canirunit import cli, github
from canirunit.report import report
from canirunit.versions import compare

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests/fixtures'


def render(files: dict, node: str | None = '19.0.0') -> tuple[int, str]:
    tools = {'node': node, 'python': '3.12.1', 'psql': None, 'docker': None}
    with contextlib.redirect_stdout(io.StringIO()) as output:
        code = report(files, 2048, [], tools, 100)
    return code, output.getvalue()


class Preflight(unittest.TestCase):
    def setUp(self):
        self.files = {p.name: p.read_text() for p in FIXTURES.iterdir() if p.is_file()}

    def test_declared_ranges_and_profiles(self):
        self.files['.env.example'] = 'DATABASE_URL\nOPENAI_BASE_URL'
        code, output = render(self.files)
        self.assertEqual(code, 1)
        for term in ('CONFLICT', 'MATCH python', 'hosted Postgres', 'Local model', 'Remote |',
                     'docker compose -f compose.yaml', 'exceeds free space'):
            self.assertIn(term, output)
        self.assertNotIn('DO_NOT_RENDER', output)

    def test_no_generic_substitution(self):
        self.files['.env.example'] = 'DATABASE_URL\nSUPABASE_URL'
        code, output = render(self.files, '20.1.0')
        self.assertEqual(code, 0)
        self.assertIn('Auth', output)
        self.assertNotIn('hosted Postgres', output)
        self.assertNotIn('Remote |', output)

    def test_missing_tool_and_optional_hint(self):
        self.assertIn('unconfirmed on trusted paths', render(self.files, None)[1])
        self.assertEqual(render({'package.json': '{}', '.nvmrc': '21'})[0], 0)

    def test_no_evidence(self):
        code, output = render({'README.md': 'run docker and postgres'})
        self.assertEqual(code, 3)
        self.assertNotIn('Container |', output)

    def test_ranges(self):
        for spec, expected in [('^0.2.1', True), ('^0.1.9', False), ('~0.2', True),
                               ('>= 0.3 || <0.1', False), ('latest', None), ('!=0.2', None)]:
            self.assertIs(compare('0.2.3', spec), expected)

    def test_url_policy(self):
        self.assertEqual(github.repository('https://github.com/a/b.git'), 'a/b')
        for suffix in ('/a/..', '/a/b?token=secret', '.evil/a/b', '/a/b/tree/main', '/a/%2e'):
            with self.assertRaises(github.Problem):
                github.repository('https://github.com' + suffix)

    def test_launcher_redacts_invalid_input(self):
        result = subprocess.run([sys.executable, '-m', 'canirunit.cli', 'inspect', 'https://secret@github.com/a/b'],
                                check=False, cwd=ROOT / 'src', capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn(b'secret', result.stderr + result.stdout)

    @patch('canirunit.github.get')
    def test_branch_and_file_policy(self, get):
        entries = [{'name': name, 'type': 'file', 'size': size} for name, size in
                   [('.env', 10), ('.env.example', 40), ('uv.lock', github.LIMIT + 1)]]
        get.side_effect = ['{"default_branch":"release/v1","private":false}', json.dumps(entries),
                           'DATABASE_URL=never-print\n']
        files, _, notes = github.fetch('a/b')
        self.assertEqual(files, {'.env.example': 'DATABASE_URL'})
        self.assertEqual(get.call_count, 3)
        self.assertTrue(get.call_args.args[0].endswith('?ref=release%2Fv1'))
        self.assertIn('oversized', notes[0])

    @patch('canirunit.github.http.client.HTTPSConnection')
    def test_no_redirect_rate_limit_and_cap(self, connection):
        response = connection.return_value.getresponse.return_value
        for response.status in (301, 429, 403, 404):
            with self.assertRaises(github.Problem):
                github.get('/repos/a/b')
        response.read.assert_not_called()
        response.status = 200
        response.read.return_value = b'12345'
        with self.assertRaises(github.Problem):
            github.get('/repos/a/b', 4)
        response.read.assert_called_once_with(5)

    def test_partial_versions_depend_on_ecosystem(self):
        self.assertTrue(compare('18.2.0', '<=18'))
        self.assertFalse(compare('18.2.0', '<=18', node=False))

    def test_container_is_independent_of_host(self):
        code, output = render({'Dockerfile': 'FROM node:22-alpine'})
        self.assertEqual(code, 0)
        self.assertIn('node:22 (container only)', output)

    def test_lockfile_data(self):
        code, output = render({'package.json': '{}', 'package-lock.json': '{"packages":{"":{}}}'})
        self.assertEqual(code, 0)
        self.assertIn('entries including root 1', output)

    def test_unsupported_syntax_cannot_block(self):
        for spec in ('>=22 || latest', '==22', '>=22, <24', '022', '22.x', '>=22-rc'):
            code, output = render({'package.json': json.dumps({'engines': {'node': spec}})})
            self.assertEqual(code, 0, spec)
            self.assertIn('UNKNOWN node', output)
        for spec in ('>=3.14 || <3', '>=3.14 <4', '~=3.14', '^4', '>=4,,<5'):
            self.assertIsNone(compare('3.12.0', spec, node=False))
        self.assertIsNone(compare('3.14.0rc1', '>=3.14', node=False))

    @patch('platform.system', return_value='Windows')
    def test_windows_instructions(self, system):
        _, output = render({'requirements.txt': 'requests'})
        self.assertIn(r'.\.venv\Scripts\python.exe', output)
        self.assertIn('partial evidence', output)

class CommandLine(unittest.TestCase):
    @patch('canirunit.cli.report', return_value=0)
    @patch('canirunit.cli.machine', return_value=({'node': None, 'python': '3.14', 'docker': None, 'psql': None}, 100))
    @patch('canirunit.cli.fetch', return_value=({}, 0, []))
    def test_direct_url_is_primary_invocation(self, fetch, machine, report):
        with patch.object(sys, 'argv', ['canirunit', 'https://github.com/pallets/flask']), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(), 0)
        fetch.assert_called_once_with('pallets/flask')

    @patch('canirunit.cli.report', return_value=0)
    @patch('canirunit.cli.machine', return_value=({'node': None, 'python': '3.14', 'docker': None, 'psql': None}, 100))
    @patch('canirunit.cli.fetch', return_value=({}, 0, []))
    def test_inspect_remains_backward_compatible(self, fetch, machine, report):
        with patch.object(sys, 'argv', ['canirunit', 'inspect', 'https://github.com/pallets/flask']), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(), 0)
        fetch.assert_called_once_with('pallets/flask')

    def test_missing_or_invalid_input_has_usage_exit_code(self):
        for argv in (['canirunit'], ['canirunit', 'else', 'https://github.com/a/b']):
            with self.subTest(argv=argv), patch.object(sys, 'argv', argv), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    cli.main()
                self.assertEqual(error.exception.code, 2)
        with patch.object(sys, 'argv', ['canirunit', 'inspect']), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(), 2)

    def test_invalid_url_redacts_credentials(self):
        result = subprocess.run([sys.executable, '-m', 'canirunit.cli', 'https://secret@github.com/a/b'],
                                check=False, cwd=ROOT / 'src', capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn(b'secret', result.stderr + result.stdout)

    def test_help_mentions_primary_and_alias(self):
        with patch.object(sys, 'argv', ['canirunit', '--help']), contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(SystemExit) as error:
                cli.main()
        self.assertEqual(error.exception.code, 0)
        self.assertIn('canirunit https://github.com/OWNER/REPO', output.getvalue())
        self.assertIn('canirunit inspect', ' '.join(output.getvalue().split()))