import stat
import unittest
from pathlib import Path, PureWindowsPath
from unittest.mock import patch

from canirunit import host


class WindowsDiscovery(unittest.TestCase):
    @patch.object(Path, 'is_file', return_value=True)
    @patch.object(Path, 'lstat')
    def test_fixed_program_files_paths(self, lstat, is_file):
        lstat.return_value.st_file_attributes = 0
        for tool in ('node', 'docker', 'psql'):
            path = PureWindowsPath(host.windows_executable(tool))
            self.assertTrue(path.is_absolute())
            self.assertEqual(path.parts[1], 'Program Files')
            self.assertEqual(path.name, tool + '.exe')
        self.assertIsNone(host.windows_executable('../unknown'))

    @patch.object(Path, 'lstat')
    def test_reparse_point_rejected(self, lstat):
        lstat.return_value.st_file_attributes = stat.FILE_ATTRIBUTE_REPARSE_POINT
        self.assertIsNone(host.windows_executable('node'))

    @patch('canirunit.host.platform.system', return_value='Windows')
    @patch('canirunit.host.windows_executable', return_value=None)
    @patch('canirunit.host.shutil.which')
    @patch('canirunit.host.subprocess.Popen')
    def test_no_path_fallback(self, launch, which, locate, system):
        self.assertIsNone(host.probe('node'))
        which.assert_not_called()
        launch.assert_not_called()

    @patch('canirunit.host.platform.system', return_value='Windows')
    @patch('canirunit.host.ctypes.windll', create=True)
    def test_memory_success_and_failure(self, windll, system):
        def fill(pointer):
            self.assertEqual(pointer._obj.length, 64)
            pointer._obj.total = 8192 * host.MB
            return 1

        api = windll.kernel32.GlobalMemoryStatusEx
        api.side_effect = fill
        self.assertEqual(host.physical_memory(), 8192)
        api.side_effect = OSError()
        self.assertIsNone(host.physical_memory())
