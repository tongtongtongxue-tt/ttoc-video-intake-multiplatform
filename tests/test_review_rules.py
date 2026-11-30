"""No production data, credentials or network used."""
import copy
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/lark-ttoc-video-intake/scripts'))
import review_rules as rules
import batch_intake as batch
import auth_minimal as auth
import onboard
import install_or_update as installer
import test_intake_v16 as fixtures


class ReviewTests(unittest.TestCase):
    def test_variants_are_bounded_and_not_auto_match(self):
        self.assertIn('腾甲', rules.name_variants('滕甲'))
        self.assertLessEqual(len(rules.name_variants('晓萍慧军伟佳杨义')), 6)
        self.assertEqual(rules.name_variants('ABC'), [])

    def test_unknown_customer_suggests_but_stops(self):
        cfg = batch.default_config()
        fields = cfg['base']['fields']
        def response(argv):
            found = argv[argv.index('--keyword')+1] == '腾甲'
            return {'data': {'field_id_list':[fields['contract'], fields['customer_name']],
                            'record_id_list':['rec1'] if found else [],
                            'data':[['TEST-001','腾甲']] if found else []}}
        cli = MagicMock()
        cli.run.side_effect = response
        with self.assertRaises(batch.WorkflowError) as caught:
            batch.search_customer(cli, cfg, '滕甲')
        self.assertEqual(caught.exception.code, 'customer_name_review_required')
        self.assertEqual(caught.exception.details['candidates'][0]['customer_name'], '腾甲')
        self.assertEqual(cfg['customers'], {})
        self.assertTrue(all(c.args[0][1] == '+record-search' for c in cli.run.call_args_list))

    def test_contract_does_not_use_fuzzy_search(self):
        cfg = batch.default_config()
        cli = MagicMock()
        cli.run.return_value = {'data':{'field_id_list':[], 'record_id_list':[], 'data':[]}}
        with self.assertRaises(batch.WorkflowError):
            batch.search_customer(cli, cfg, 'TEST-001_滕甲')
        self.assertEqual(cli.run.call_count, 1)

    def test_approval_binding_and_thresholds(self):
        cfg = batch.default_config()
        report = {'date':'2026-11-30','root':'D:/finished','files':[
            {'file_name':f'{i}.mp4','path':f'D:/finished/{i}.mp4','size_bytes':10,
             'sha256':str(i), 'state':'new','customer_record_id':'r1'} for i in range(31)]}
        review = rules.review_batch(report,cfg)
        self.assertTrue(review['required'])
        reverse = copy.deepcopy(report)
        reverse['files'].reverse()
        self.assertEqual(review['token'], rules.review_batch(reverse,cfg)['token'])
        reverse['files'][0]['sha256'] = 'changed'
        self.assertNotEqual(review['token'], rules.review_batch(reverse,cfg)['token'])
        report['files'] = report['files'][:1]
        self.assertFalse(rules.review_batch(report,cfg)['required'])
        cfg['review_policy']['max_file_bytes'] = 5
        self.assertTrue(rules.review_batch(report,cfg)['required'])
        cfg['review_policy']['max_file_bytes'] = -1
        with self.assertRaises(ValueError):
            rules.review_batch(report,cfg)

    def test_invalid_auth_shape_never_reauthorizes(self):
        for identities in ([1], {'user':None}, {'user':{'scope':[{}]}}):
            state = {'verified':True,'identity':'user','identities':identities}
            with patch.object(sys,'argv',['auth','--start']), patch.object(batch,'LarkCLI',return_value=SimpleNamespace(executable='mock',environment={})), patch.object(auth.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=json.dumps(state),stderr='')) as run, redirect_stdout(io.StringIO()):
                self.assertEqual(auth.main(),2)
                self.assertEqual(run.call_count,1)

    def test_onboard_failure_never_configures_or_retries(self):
        with patch.object(sys,'argv',['onboard','--cli','mock']), patch.object(sys.stdin,'isatty',return_value=True), patch.object(batch,'LarkCLI',return_value=SimpleNamespace(executable='mock')), patch.object(onboard.subprocess,'run',return_value=SimpleNamespace(returncode=2,stdout='{"ok":false}',stderr='')) as run, patch('builtins.input') as ask, redirect_stdout(io.StringIO()):
            self.assertEqual(onboard.main(),2)
            self.assertEqual(run.call_count,1)
            ask.assert_not_called()

    def test_new_agent_requires_verified_destination(self):
        for platform in ('workbuddy','custom'):
            with self.assertRaises(installer.InstallError):
                installer.default_destination(platform)


class BatchReviewTests(unittest.TestCase):
    setUp = fixtures.LayoutTests.setUp
    video = fixtures.LayoutTests.video
    config = fixtures.LayoutTests.config
    args = fixtures.LayoutTests.args
    mocks = fixtures.LayoutTests.mocks
    def test_review_stops_before_any_cloud_write(self):
        self.video('media/客户甲/10.21/1.mp4')
        self.video('media/客户甲/10.21/2.mp4', b'other')
        path,cfg = self.config()
        cfg['review_policy'] = {'max_new_files':1}
        batch.atomic_write_json(path,cfg)
        with patch.object(batch,'LarkCLI',return_value=self.mocks()), patch.object(batch,'preflight',return_value={}), patch.object(batch,'resolve_customer',return_value=({'record_id':'rec-test','contract_no':'TEST-001','customer_name':'客户甲'},False)), patch.object(batch,'create_record',return_value='rec-video') as create, patch.object(batch,'upload_attachment') as upload, patch.object(batch,'verify_uploaded',return_value='V1'):
            args = self.args(path)
            _, report = batch.execute(args)
            self.assertEqual(report['error']['code'],'batch_review_required')
            create.assert_not_called()
            upload.assert_not_called()
            token = report['review']['token']
            self.video('media/客户甲/10.21/3.mp4', b'new')
            args.approve_review = token
            _, changed = batch.execute(args)
            self.assertEqual(changed['error']['code'],'review_changed')
            create.assert_not_called()
            args.approve_review = changed['review']['token']
            _, uploaded = batch.execute(args)
            self.assertTrue(uploaded['ok'], uploaded)
            self.assertEqual(create.call_count,3)


if __name__ == '__main__':
    unittest.main()
