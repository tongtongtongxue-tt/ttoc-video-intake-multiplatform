"""Exercise CMD entrypoints under a process-only Restricted policy; no live setup/auth."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT/'skills/lark-ttoc-video-intake/scripts'


@unittest.skipUnless(os.name == 'nt', 'Windows entrypoints')
class EntryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='ttoc-launch-test-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = os.environ.copy()
        self.env['PSExecutionPolicyPreference'] = 'Restricted'

    def launch(self, path, args='', answer=''):
        return subprocess.run(['cmd.exe','/d','/c',path.name,*args.split()],cwd=path.parent,input=answer,
                              env=self.env,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=30)

    def setup_fixture(self):
        shutil.copy2(ROOT/'Setup.cmd',self.root/'Setup.cmd')
        (self.root/'setup.ps1').write_text("param([switch]$Authorize)\nif ($Authorize) { exit 9 }\nWrite-Output ('TEST_SETUP_POLICY=' + (Get-ExecutionPolicy))\nexit 0\n",encoding='utf8')
        return self.root/'Setup.cmd'

    def test_cancel_does_not_start_setup(self):
        result = self.launch(self.setup_fixture(),answer='N\n')
        self.assertEqual(result.returncode,3,result.stdout+result.stderr)
        self.assertNotIn('TEST_SETUP_POLICY=',result.stdout)

    def test_confirm_runs_only_temporary_policy(self):
        result = self.launch(self.setup_fixture(),answer='Y\n')
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('TEST_SETUP_POLICY=Bypass',result.stdout,result.stdout+result.stderr)
        check = subprocess.run(['powershell.exe','-NoProfile','-Command',"Import-Module ($PSHOME + '/Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1'); Get-ExecutionPolicy"],
                               env=self.env,capture_output=True,text=True,timeout=15)
        self.assertEqual(check.stdout.strip(),'Restricted')

    def test_daily_entry_does_not_need_ps1(self):
        result = self.launch(SCRIPTS/'run.cmd','batch_intake --help')
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('--summary-only',result.stdout)

    def test_unknown_task_is_rejected(self):
        result = self.launch(SCRIPTS/'run.cmd','unknown-task')
        self.assertEqual(result.returncode,2,result.stdout+result.stderr)


if __name__ == '__main__':
    unittest.main()
