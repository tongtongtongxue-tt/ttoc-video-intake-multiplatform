import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/lark-ttoc-video-intake/scripts'))
"""Offline authorization regression checks; never contacts Feishu."""
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import auth_minimal as auth


class AuthGuardTests(unittest.TestCase):
    def check(self, state, status_code=0, login=False):
        status = SimpleNamespace(returncode=status_code, stdout=json.dumps(state), stderr='')
        response = SimpleNamespace(returncode=0, stdout=json.dumps(
            {'verification_url': 'https://example.invalid', 'device_code': 'test'}), stderr='')
        cli = SimpleNamespace(executable='mock', environment={})
        with patch.object(sys, 'argv', ['auth', '--start']), patch.object(
                auth.batch, 'LarkCLI', return_value=cli), patch.object(
                auth.subprocess, 'run', side_effect=[status, response]) as run, patch.object(auth, 'emit'):
            code = auth.main()
            self.assertEqual(run.call_count, 2 if login else 1)
            return code, run

    def test_failure_does_not_login(self):
        self.assertEqual(self.check({}, 1)[0], 2)

    def test_valid_does_not_login(self):
        self.assertEqual(self.check({'verified': True, 'identity': 'user',
            'identities': {'user': {'scope': list(auth.SCOPES)}}})[0], 0)

    def test_only_missing_scope_requested(self):
        code, run = self.check({'verified': True, 'identity': 'user',
            'identities': {'user': {'scope': list(auth.SCOPES[:-1])}}}, login=True)
        self.assertEqual(code, 0)
        argv = run.call_args.args[0]
        self.assertEqual(argv[argv.index('--scope') + 1], auth.SCOPES[-1])

    def test_unknown_identity_stops(self):
        self.assertEqual(self.check({'verified': False, 'identities': {'user': {}}})[0], 2)


if __name__ == '__main__':
    unittest.main()
