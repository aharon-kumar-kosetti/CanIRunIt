import ctypes
import os
import platform
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

MB = 1024**2


def windows_executable(tool: str) -> str | None:
    root = Path(r'C:\Program Files')
    candidates = {
        'node': ['nodejs/node.exe'],
        'docker': ['Docker/Docker/resources/bin/docker.exe'],
        'psql': [f'PostgreSQL/{major}/bin/psql.exe' for major in range(20, 11, -1)],
    }
    for relative in candidates.get(tool, []):
        path = root / relative
        try:
            # Reject junctions and symlinks, including version-manager shims.
            for part in [*reversed(path.parents), path]:
                if part.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    break
            else:
                if path.is_file():
                    return str(path)
        except OSError:
            continue
    return None


def physical_memory() -> int | None:
    try:
        if platform.system() == 'Windows':
            class MemoryStatus(ctypes.Structure):
                _fields_ = [('length', ctypes.c_uint32), ('load', ctypes.c_uint32),
                            ('total', ctypes.c_uint64), ('rest', ctypes.c_uint64 * 6)]

            status = MemoryStatus()
            status.length = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return status.total // MB
            return None
        return os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE') // MB
    except (ValueError, AttributeError, OSError):
        return None


def probe(tool: str) -> str | None:
    if platform.system() == 'Windows':
        exe = windows_executable(tool)
        env = {'SystemRoot': r'C:\Windows', 'PATH': r'C:\Windows\System32'}
    elif os.name == 'posix':
        path = '/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin'
        exe = shutil.which(tool, path=path)
        env = {'PATH': path}
    else:
        return None
    if not exe:
        return None
    try:
        with tempfile.TemporaryDirectory() as home:
            with subprocess.Popen([exe, '--version'], cwd=home, env={**env, 'HOME': home},
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as proc:
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    return None
                found = re.search(rb'\d{1,5}\.\d{1,5}(?:\.\d{1,5})?', proc.stdout.read(512))
                if found and not proc.returncode:
                    return found[0].decode()
    except OSError:
        pass
    return None


def machine() -> tuple[dict[str, str | None], int]:
    ram = physical_memory()
    gpu = 'unknown'
    vendors = Path('/sys/class/drm').glob('card[0-9]*/device/vendor') if platform.system() == 'Linux' else ()
    for vendor in vendors:
        try:
            gpu = {'0x10de': 'NVIDIA', '0x1002': 'AMD', '0x8086': 'Intel'}.get(
                vendor.read_text().strip(), 'present')
            break
        except OSError:
            pass
    print(f'{platform.system()} {platform.machine()} | {os.cpu_count()} logical CPUs | '
          f'RAM {ram or "?"} MiB | GPU {gpu}')
    tools = {tool: probe(tool) for tool in ['node', 'docker', 'psql']}
    tools['python'] = platform.python_version()
    return tools, shutil.disk_usage('.').free // MB
