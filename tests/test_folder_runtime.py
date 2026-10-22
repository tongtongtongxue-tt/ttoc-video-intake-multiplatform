"""Folder entrypoint checks; dry-run must not change private data or authorize."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT/'skills/lark-ttoc-video-intake/scripts/prepare_runtime.ps1'

@unittest.skipUnless(os.name == 'nt', 'Windows bootstrap')
class FolderRuntimeTests(unittest.TestCase):
    def test_dry_run_creates_nothing(self):
        with tempfile.TemporaryDirectory(prefix='ttoc-folder-test-') as folder:
            env = dict(os.environ, LOCALAPPDATA=folder)
            result = subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass',
                                     '-File',str(SCRIPT),'-DryRun'], env=env,
                                    capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            data = json.loads(result.stdout)
            self.assertEqual(data['Changes'],'none')
            self.assertEqual(data['Authorization'],'not_started')
            self.assertEqual(list(Path(folder).iterdir()),[])

    def test_unsupported_architecture_leaves_no_data(self):
        with tempfile.TemporaryDirectory(prefix='ttoc-folder-test-') as folder:
            env = dict(os.environ, LOCALAPPDATA=folder, PROCESSOR_ARCHITECTURE='ARM64')
            result = subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass',
                                     '-File',str(SCRIPT)],env=env,capture_output=True,text=True,timeout=30)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual(list(Path(folder).iterdir()),[])

if __name__ == '__main__':
    unittest.main()
