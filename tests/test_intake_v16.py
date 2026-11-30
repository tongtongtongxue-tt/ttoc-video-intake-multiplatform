"""Isolated tests: no real Feishu calls, production config or video writes."""
import json
import os
import sys
import tempfile
import unittest
import io
import subprocess
import shutil
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch, MagicMock

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/lark-ttoc-video-intake/scripts'
sys.path.insert(0, str(SCRIPTS))
import batch_intake as batch
import folder_layout as layout
import auth_minimal
import install_or_update as installer
import setup_colleague
import onboard


class LayoutTests(unittest.TestCase):
    def test_raw_footage_is_excluded(self):
        self.video('客户甲/11.19/1.mp4')
        self.video('客户甲/11.19素材/2.mp4')
        self.video('客户甲/11.19 素材/3.mp4')
        self.video('素材客户/11.19/4.mp4')
        self.video('客户乙/11.19待剪/5.mp4')
        jobs, issues = layout.discover(self.root, '2026-11-19', None)
        self.assertEqual(issues, [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]['folder'], self.root/'客户甲/11.19')
        with self.assertRaises(ValueError):
            layout.explicit_folder(self.root, self.root/'客户甲/11.19素材', '客户甲')

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='ttoc-test-')
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def video(self, relative, content=b'test-video'):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def test_all_presets(self):
        for i, template in enumerate(layout.PRESETS):
            base = self.root / str(i)
            relative = template.format(customer='客户甲', country='法国', date='2026.10.21')
            self.video(f'{i}/{relative}/1.MP4')
            jobs, issues = layout.discover(base, '2026-10-21', None, template)
            self.assertEqual(len(jobs), 1)
            self.assertEqual(jobs[0]['customer_folder'], '客户甲')
            self.assertEqual(issues, [])

    def test_multiple_countries_and_old_year_excluded(self):
        for country in ['法国', '德国']:
            self.video(f'客户甲/{country}/10.21/1.mp4')
            self.video(f'客户甲/{country}/2025.10.21/2.mp4')
        jobs, _ = layout.discover(self.root, '2026-10-21', None, '{customer}/{country}/{date}')
        self.assertEqual(len(jobs), 2)

    def test_ambiguous_dates_stop(self):
        self.video('客户甲/10.21/1.mp4')
        self.video('客户甲/2026-10-21/2.mp4')
        jobs, issues = layout.discover(self.root, '2026-10-21', None)
        self.assertEqual(jobs, [])
        self.assertEqual(issues[0]['type'], 'ambiguous_date_folder')

    def test_unsupported_layouts(self):
        for value in ['../{customer}/{date}', '{customer}/**/{date}', '{date}', '{date}/{date}/{customer}', '/{customer}/{date}']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                layout.validate_layout(value)

    def test_explicit_folder_boundary(self):
        self.video('客户甲/10.21/1.mp4')
        with self.assertRaises(ValueError):
            layout.explicit_folder(self.root, self.root.parent, '客户甲')
        with self.assertRaises(ValueError):
            layout.explicit_folder(self.root, self.root, '')

    def test_hidden_and_history(self):
        self.video('客户甲/10.21/1.mp4')
        self.video('客户甲/10.20/2.mp4')
        self.video('.隐藏/10.21/3.mp4')
        jobs, _ = layout.discover(self.root, '2026-10-21', None)
        self.assertEqual(len(jobs), 1)

    def config(self, template=layout.DEFAULT_LAYOUT):
        cfg = batch.default_config()
        cfg.update(root=str(self.root / 'media'), layout=template, stability_seconds=0,
                   ledger_path=str(self.root / 'ledger.sqlite3'), log_dir=str(self.root / 'logs'))
        cfg['customers'] = {'客户甲': {'record_id':'rec-test', 'contract_no':'TEST-001', 'customer_name':'客户甲'}}
        path = self.root / 'config.json'
        batch.atomic_write_json(path, cfg)
        return path, cfg

    def args(self, path):
        return batch.build_parser().parse_args(['--config', str(path), '--date','2026-10-21','--commit'])

    def mocks(self):
        cli = MagicMock()
        cli.call_count = cli.failure_count = cli.automatic_retries = 0
        cli.calls = []
        cli.metrics.return_value = {'calls':0,'failures':0,'automatic_retries':0}
        return cli

    def test_same_content_across_countries_creates_once(self):
        self.video('media/客户甲/法国/10.21/1.mp4')
        self.video('media/客户甲/德国/10.21/2.mp4')
        path, _ = self.config('{customer}/{country}/{date}')
        with patch.object(batch,'LarkCLI',return_value=self.mocks()), patch.object(batch,'preflight',return_value={'user_name':'test'}), patch.object(batch,'resolve_customer',return_value=({'record_id':'rec-test','contract_no':'TEST-001','customer_name':'客户甲'},False)), patch.object(batch,'create_record',return_value='rec-video') as create, patch.object(batch,'upload_attachment') as upload, patch.object(batch,'verify_uploaded',return_value='TESTV1'):
            _, report = batch.execute(self.args(path))
            self.assertTrue(report['ok'], report)
            self.assertEqual(create.call_count, 1)
            self.assertEqual(upload.call_count, 1)
            self.assertEqual(report['summary']['results']['skipped_duplicate_batch'], 1)
        with patch.object(batch,'LarkCLI', side_effect=AssertionError('No API on no-op')):
            _, report = batch.execute(self.args(path))
            self.assertEqual(report['status'], 'all_already_uploaded')

    def test_failed_upload_then_recovery_never_recreates(self):
        self.video('media/客户甲/10.21/1.mp4')
        path, _ = self.config()
        with patch.object(batch,'LarkCLI',return_value=self.mocks()), patch.object(batch,'preflight',return_value={}), patch.object(batch,'resolve_customer',return_value=({'record_id':'rec-test','contract_no':'TEST-001','customer_name':'客户甲'},False)), patch.object(batch,'create_record',return_value='rec-video') as create, patch.object(batch,'upload_attachment',side_effect=batch.WorkflowError('network','test')):
            _, report = batch.execute(self.args(path))
            self.assertFalse(report['ok'])
            self.assertEqual(create.call_count,1)
        with patch.object(batch,'LarkCLI',return_value=self.mocks()), patch.object(batch,'preflight',return_value={}), patch.object(batch,'resolve_customer',return_value=({'record_id':'rec-test','contract_no':'TEST-001','customer_name':'客户甲'},False)), patch.object(batch,'create_record',side_effect=AssertionError('must not recreate')), patch.object(batch,'upload_attachment') as upload, patch.object(batch,'verify_uploaded',return_value='TESTV1'):
            _, report = batch.execute(self.args(path))
            self.assertTrue(report['ok'],report)
            self.assertEqual(upload.call_count,0)
            self.assertEqual(report['summary']['results']['recovered_verified'],1)

    def test_scope_profile(self):
        self.assertEqual(len(auth_minimal.SCOPES),7)
        self.assertNotIn('search:docs:read',auth_minimal.SCOPES)
        self.assertIn('docs:document.media:upload',auth_minimal.SCOPES)

    def test_changed_file_rejected_before_upload(self):
        path = self.video('snapshot/1.mp4')
        before = path.stat()
        row = {'path':str(path),'size_bytes':before.st_size,'mtime_ns':before.st_mtime_ns}
        batch.verify_local_snapshot(row)
        path.write_bytes(b'new incomplete output')
        with self.assertRaises(batch.WorkflowError):
            batch.verify_local_snapshot(row)

    def test_install_dry_run_preserves_destination(self):
        dest = self.root / 'skills/lark-ttoc-video-intake'
        args = installer.build_parser().parse_args(['--source',str(SCRIPTS.parent),'--destination',str(dest),'--dry-run'])
        result = installer.install(args)
        self.assertTrue(result['ok'])
        self.assertFalse(dest.exists())

    def test_unsafe_install_target(self):
        args = installer.build_parser().parse_args(['--source',str(SCRIPTS.parent),'--destination',str(self.root),'--dry-run'])
        with self.assertRaises(installer.InstallError):
            installer.install(args)

    def test_setup_requires_layout_and_preserves_existing(self):
        config = self.root / 'private/config.json'
        argv = ['setup', '--root', str(self.root), '--config', str(config), '--json']
        with patch.object(sys, 'argv', argv), redirect_stdout(io.StringIO()):
            self.assertEqual(setup_colleague.main(), 2)
        self.assertFalse(config.exists())
        config.parent.mkdir()
        config.write_text('{"root":"private"}', encoding='utf8')
        original = config.read_bytes()
        with patch.object(sys, 'argv', argv + ['--layout','{date}/{customer}']), redirect_stdout(io.StringIO()):
            self.assertEqual(setup_colleague.main(), 0)
        self.assertEqual(config.read_bytes(), original)

    def test_auth_valid_no_login(self):
        state = {'verified':True, 'identity':'user', 'identities':{'user':{'scope':list(auth_minimal.SCOPES)}}}
        response = subprocess.CompletedProcess([], 0, json.dumps(state), '')
        with patch.object(sys,'argv',['auth','--start']), patch.object(batch,'LarkCLI',return_value=self.mocks()), patch.object(auth_minimal.subprocess,'run',return_value=response) as run, redirect_stdout(io.StringIO()):
            self.assertEqual(auth_minimal.main(), 0)
            self.assertEqual(run.call_count, 1)

    def test_auth_new_only_seven_scopes(self):
        responses = [subprocess.CompletedProcess([], 0, json.dumps({'verification_url':'https://example.invalid/consent','device_code':'test-code'}), '')]
        with patch.object(sys,'argv',['auth','--start','--reauthorize']), patch.object(batch,'runtime_root',return_value=self.root), patch.object(batch,'LarkCLI',return_value=self.mocks()), patch.object(auth_minimal.subprocess,'run',side_effect=responses) as run, redirect_stdout(io.StringIO()):
            self.assertEqual(auth_minimal.main(), 0)
            command = run.call_args_list[0].args[0]
            self.assertNotIn('--domain', command)
            self.assertEqual(set(command[command.index('--scope')+1].split()), set(auth_minimal.SCOPES))
            self.assertIn('--no-wait', command)
            self.assertEqual(run.call_count, 1, 'Starting authorization must not wait for QR rendering')

    def test_qr_timeout_preserves_url(self):
        url = 'https://example.invalid/consent?a=1%2B2&b=test'
        with patch.object(batch,'runtime_root',return_value=self.root), patch.object(auth_minimal.subprocess,'run',side_effect=subprocess.TimeoutExpired('qrcode',15)):
            result = auth_minimal.qrcode(self.mocks(),url)
        self.assertEqual(result['verification_url'],url)
        self.assertEqual(result['status'],'qrcode_unavailable')
        self.assertFalse(result['ok'])

    def test_qr_success_requires_actual_image(self):
        def fake_run(argv, **kwargs):
            (Path(kwargs['cwd'])/argv[-1]).write_bytes(b'fake-test-png')
            return subprocess.CompletedProcess(argv,0,b'',b'')
        with patch.object(batch,'runtime_root',return_value=self.root), patch.object(auth_minimal.subprocess,'run',side_effect=fake_run):
            result = auth_minimal.qrcode(self.mocks(),'https://example.invalid/consent')
        self.assertTrue(result['ok'])
        self.assertTrue(Path(result['qrcode_path']).is_file())

    def test_missing_link_not_authorized(self):
        responses = [subprocess.CompletedProcess([],0,json.dumps({'verified':True,'identity':'user','identities':{'user':{'scope':[]}}}),''),subprocess.CompletedProcess([],0,'{"ok":true}','')]
        output = io.StringIO()
        with patch.object(sys,'argv',['auth','--start']), patch.object(batch,'LarkCLI',return_value=self.mocks()), patch.object(auth_minimal.subprocess,'run',side_effect=responses), redirect_stdout(output):
            self.assertEqual(auth_minimal.main(),2)
        self.assertEqual(json.loads(output.getvalue())['status'],'authorization_response_invalid')

    def test_authorization_error_no_qr_or_config_reset(self):
        responses = [subprocess.CompletedProcess([],0,json.dumps({'verified':True,'identity':'user','identities':{'user':{'scope':[]}}}),''),subprocess.CompletedProcess([],2,'','{"ok":false,"error":{"message":"test permission failure"}}')]
        with patch.object(sys,'argv',['auth','--start']), patch.object(batch,'LarkCLI',return_value=self.mocks()), patch.object(auth_minimal.subprocess,'run',side_effect=responses) as run, redirect_stdout(io.StringIO()):
            self.assertEqual(auth_minimal.main(),2)
            self.assertEqual(run.call_count,2)
            self.assertNotIn('config',run.call_args.args[0])

    def test_wizard_displays_url_before_qr_even_browser_fails(self):
        url = 'https://example.invalid/consent?opaque=1%2B2'
        output = io.StringIO()
        def fake_qr(cli, seen_url):
            self.assertEqual(seen_url,url)
            self.assertIn(url,output.getvalue(),'URL must be visible before QR work')
            return {'ok':False,'message':'二维码失败，请用链接'}
        with patch.object(onboard.webbrowser,'open',side_effect=OSError('test')), patch.object(auth_minimal,'qrcode',side_effect=fake_qr), redirect_stdout(output):
            onboard.present_authorization(self.mocks(),{'verification_url':url})
        self.assertIn('二维码失败',output.getvalue())

    def test_wizard_opens_qr_image(self):
        picture = self.root/'qrcode.png'
        picture.write_bytes(b'fake-test-png')
        with patch.object(onboard.webbrowser,'open',return_value=True), patch.object(auth_minimal,'qrcode',return_value={'ok':True,'qrcode_path':str(picture)}), patch.object(onboard.os,'startfile',create=True) as launch, redirect_stdout(io.StringIO()):
            onboard.present_authorization(self.mocks(),{'verification_url':'https://example.invalid/consent'})
            if os.name == 'nt':
                launch.assert_called_once_with(str(picture))

    def test_first_install_user_flow_completes_after_confirmation(self):
        payload = {'status':'waiting_for_authorization','verification_url':'https://example.invalid/consent','device_code':'test-only'}
        responses = [subprocess.CompletedProcess([],0,json.dumps(payload),''),
                     subprocess.CompletedProcess([],0,'{"ok":true}',''),
                     subprocess.CompletedProcess([],0,'','')]
        with patch.object(sys,'argv',['onboard','--cli','test-cli','--reauthorize']), patch.object(sys.stdin,'isatty',return_value=True), patch.object(batch,'LarkCLI',return_value=self.mocks()), patch.object(onboard.subprocess,'run',side_effect=responses) as run, patch('builtins.input',side_effect=['authorize','done']), patch.object(onboard,'present_authorization') as show, redirect_stdout(io.StringIO()):
            self.assertEqual(onboard.main(),0)
            show.assert_called_once()
            self.assertIn('--reauthorize',run.call_args_list[0].args[0])
            self.assertIn('--complete',run.call_args_list[1].args[0])
            self.assertTrue(any('self_check.py' in str(value) for value in run.call_args_list[2].args[0]))

    def test_install_update_backups_private_data_unchanged(self):
        dest = self.root / 'agent/skills/lark-ttoc-video-intake'
        private = self.root / 'private/config.json'
        private.parent.mkdir()
        private.write_text('{"root":"unchanged"}', encoding='utf8')
        args = installer.build_parser().parse_args(['--source',str(SCRIPTS.parent),'--destination',str(dest)])
        with patch.object(installer,'runtime_config_path',return_value=private), patch.object(installer,'offline_self_check',return_value={'status':'passed'}):
            self.assertEqual(installer.install(args)['status'],'installed')
            (dest/'VERSION').write_text('1.5.0\n',encoding='utf8')
            result = installer.install(args)
            self.assertEqual(result['status'],'updated')
            self.assertEqual((Path(result['backup'])/'VERSION').read_text().strip(),'1.5.0')
            self.assertEqual(private.read_text(),'{"root":"unchanged"}')
            self.assertEqual(installer.install(args)['status'],'already_current')

    def test_verify_empty_requires_matching_customer(self):
        config = batch.default_config()
        fields = config['base']['fields']
        cli = self.mocks()
        row = {'record_id':'video','customer_record_id':'client','file_name':'1.mp4','size_bytes':1}
        def response(customer, attachment):
            return {'data':{'field_id_list':[fields['customer_link'],fields['attachment'],fields['video_number']],
                            'record_id_list':['video'],'data':[[[{'id':customer}],attachment,'V1']]}}
        cli.run.return_value = response('wrong', [])
        with self.assertRaises(batch.WorkflowError):
            batch.verify_uploaded(cli,config,row,allow_empty=True)
        cli.run.return_value = response('client', [])
        self.assertIsNone(batch.verify_uploaded(cli,config,row,allow_empty=True))
        cli.run.return_value = response('client',[{'name':'wrong.mp4','size':1}])
        with self.assertRaises(batch.WorkflowError):
            batch.verify_uploaded(cli,config,row,allow_empty=True)

    def test_empty_attachment_recovery_uses_existing_row(self):
        self.video('media/客户甲/10.21/1.mp4')
        path, _ = self.config()
        common = dict(record_id='rec-test',contract_no='TEST-001',customer_name='客户甲')
        with patch.object(batch,'LarkCLI',return_value=self.mocks()), patch.object(batch,'preflight',return_value={}), patch.object(batch,'resolve_customer',return_value=(common,False)), patch.object(batch,'create_record',return_value='rec-video'), patch.object(batch,'upload_attachment',side_effect=batch.WorkflowError('network','test')):
            _, report = batch.execute(self.args(path))
            self.assertFalse(report['ok'])
        with patch.object(batch,'LarkCLI',return_value=self.mocks()), patch.object(batch,'preflight',return_value={}), patch.object(batch,'resolve_customer',return_value=(common,False)), patch.object(batch,'create_record',side_effect=AssertionError('must not recreate')), patch.object(batch,'upload_attachment') as upload, patch.object(batch,'verify_uploaded',side_effect=[None,'TESTV1']):
            _, report = batch.execute(self.args(path))
            self.assertTrue(report['ok'],report)
            self.assertEqual(upload.call_count,1)
            self.assertEqual(report['summary']['results']['uploaded_now'],1)


if __name__ == '__main__':
    unittest.main()
