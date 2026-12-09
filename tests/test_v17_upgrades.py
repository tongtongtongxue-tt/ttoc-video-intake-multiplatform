"""Isolated unit tests for v1.7.0 upgrades: guarded 800030302 retry, date ranges, folder-date alignment, and multi-agent sync."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/lark-ttoc-video-intake/scripts"
sys.path.insert(0, str(SCRIPTS))
import batch_intake as batch
import install_or_update as installer
import review_rules as rules
import usage_report


class MultipartJsonAndRetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ttoc-v17-test-")
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def _video(self, relative, content=b"test-video"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def _config(self):
        cfg = batch.default_config()
        cfg.update(
            root=str(self.root / "media"),
            stability_seconds=0,
            ledger_path=str(self.root / "ledger.sqlite3"),
            log_dir=str(self.root / "logs"),
        )
        cfg["customers"] = {
            "客户甲": {"record_id": "rec-cust-1", "contract_no": "TEST-001", "customer_name": "客户甲"},
            "客户乙": {"record_id": "rec-cust-2", "contract_no": "TEST-002", "customer_name": "客户乙"},
        }
        path = self.root / "config.json"
        batch.atomic_write_json(path, cfg)
        return path, cfg

    def _mock_cli(self):
        cli = MagicMock()
        cli.call_count = 0
        cli.failure_count = 0
        cli.automatic_retries = 0
        cli.calls = []
        cli.metrics.side_effect = lambda: {
            "calls": cli.call_count,
            "failures": cli.failure_count,
            "automatic_retries": cli.automatic_retries,
            "duration_seconds": 0,
            "operations": {},
        }
        return cli

    def test_json_from_output_extracts_trailing_json_after_multipart_lines(self):
        raw = (
            "Uploading attachment: 1.mp4 -> record rec123 field 视频原件（一条视频一个）\n"
            "File exceeds 20MB, using multipart upload\n"
            '{\n'
            '  "ok": false,\n'
            '  "identity": "user",\n'
            '  "error": {\n'
            '    "type": "api",\n'
            '    "subtype": "unknown",\n'
            '    "code": 800030302,\n'
            '    "message": "not_found",\n'
            '    "log_id": "202612091317445937"\n'
            '  }\n'
            '}\n'
        )
        parsed = batch.json_from_output(raw)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["error"]["code"], 800030302)
        safe = batch.safe_lark_error(parsed, raw)
        self.assertEqual(safe["code"], 800030302)
        self.assertEqual(safe["log_id"], "202612091317445937")

    def test_800030302_guarded_retry_verifies_empty_and_never_recreates(self):
        self._video("media/客户甲/12.7/1.mp4", b"video-bytes")
        cfg_path, _ = self._config()
        err_800030302 = batch.WorkflowError(
            "lark_cli_failed",
            "飞书命令执行失败。",
            {"lark_error": {"code": 800030302, "message": "not_found"}},
        )
        cli = self._mock_cli()
        upload_calls = {"n": 0}

        def fake_upload(_cli, _cfg, _row):
            upload_calls["n"] += 1
            if upload_calls["n"] == 1:
                raise err_800030302

        verify_results = [None, "KLFv11946"]

        def fake_verify(_cli, _cfg, _row, allow_empty=False, expected_completed_date=None):
            return verify_results.pop(0)

        args = batch.build_parser().parse_args(["--config", str(cfg_path), "--date", "2026-12-07", "--commit"])
        with (
            patch.object(batch, "LarkCLI", return_value=cli),
            patch.object(batch, "preflight", return_value={"user_name": "tester"}),
            patch.object(
                batch,
                "resolve_customer",
                return_value=({"record_id": "rec-cust-1", "contract_no": "TEST-001", "customer_name": "客户甲"}, False),
            ),
            patch.object(batch, "create_record", return_value="rec-vid-1") as create_mock,
            patch.object(batch, "upload_attachment", side_effect=fake_upload),
            patch.object(batch, "verify_uploaded", side_effect=fake_verify),
            patch.object(batch.time, "sleep") as sleep_mock,
        ):
            _, report = batch.execute(args)
            self.assertTrue(report["ok"], report)
            self.assertEqual(create_mock.call_count, 1)
            self.assertEqual(upload_calls["n"], 2)
            self.assertEqual(cli.automatic_retries, 1)
            self.assertEqual(report["summary"]["automatic_retries"], 1)
            self.assertEqual(report["files"][0]["video_number"], "KLFv11946")
            sleep_mock.assert_called_once_with(2.0)

    def test_800030302_pre_retry_verify_skips_reupload_if_already_landed(self):
        cli = self._mock_cli()
        cfg = batch.default_config()
        row = {"record_id": "rec-vid-1", "customer_record_id": "rec-cust-1", "file_name": "1.mp4", "size_bytes": 10}
        err_800030302 = batch.WorkflowError(
            "lark_cli_failed",
            "飞书命令执行失败。",
            {"lark_error": {"code": 800030302, "message": "not_found"}},
        )
        with (
            patch.object(batch, "upload_attachment", side_effect=err_800030302) as upload_mock,
            patch.object(batch, "verify_uploaded", return_value="KLFv20001") as verify_mock,
            patch.object(batch.time, "sleep"),
        ):
            recovered = batch.upload_attachment_with_guarded_retry(cli, cfg, row, retry_delays=(0.0, 0.0))
            self.assertEqual(recovered, "KLFv20001")
            self.assertEqual(upload_mock.call_count, 1)
            self.assertEqual(verify_mock.call_count, 1)
            self.assertEqual(cli.automatic_retries, 0)

    def test_non_800030302_error_never_retries(self):
        cli = self._mock_cli()
        cfg = batch.default_config()
        row = {"record_id": "rec-vid-1"}
        other_err = batch.WorkflowError(
            "lark_cli_failed",
            "飞书命令执行失败。",
            {"lark_error": {"code": 99991663, "message": "permission_denied"}},
        )
        with (
            patch.object(batch, "upload_attachment", side_effect=other_err) as upload_mock,
            patch.object(batch, "verify_uploaded") as verify_mock,
        ):
            with self.assertRaises(batch.WorkflowError):
                batch.upload_attachment_with_guarded_retry(cli, cfg, row, retry_delays=(0.0,))
            self.assertEqual(upload_mock.call_count, 1)
            verify_mock.assert_not_called()
            self.assertEqual(cli.automatic_retries, 0)

    def test_verification_mismatch_during_retry_stops_immediately(self):
        cli = self._mock_cli()
        cfg = batch.default_config()
        row = {"record_id": "rec-vid-1"}
        err_800030302 = batch.WorkflowError(
            "lark_cli_failed",
            "飞书命令执行失败。",
            {"lark_error": {"code": 800030302, "message": "not_found"}},
        )
        with (
            patch.object(batch, "upload_attachment", side_effect=err_800030302) as upload_mock,
            patch.object(
                batch,
                "verify_uploaded",
                side_effect=batch.WorkflowError("upload_verification_failed", "关联客户与本批次客户不一致。"),
            ),
            patch.object(batch.time, "sleep"),
        ):
            with self.assertRaises(batch.WorkflowError) as caught:
                batch.upload_attachment_with_guarded_retry(cli, cfg, row, retry_delays=(0.0, 0.0))
            self.assertEqual(caught.exception.code, "upload_verification_failed")
            self.assertEqual(upload_mock.call_count, 1)
            self.assertEqual(cli.automatic_retries, 0)

    def test_date_range_single_preflight_and_usage_report(self):
        self._video("media/客户甲/12.7/1.mp4", b"day7-a")
        self._video("media/客户甲/12.8/2.mp4", b"day8-a")
        self._video("media/客户乙/12.9/3.mp4", b"day9-b")
        cfg_path, _ = self._config()

        def fake_resolve(_cli, cfg, key, _offline):
            m = cfg["customers"][key]
            return {"record_id": m["record_id"], "contract_no": m["contract_no"], "customer_name": m["customer_name"]}, False

        created_counter = {"n": 0}

        def fake_create(_cli, _cfg, customer_record_id, completed_at=None):
            created_counter["n"] += 1
            return f"rec-range-{created_counter['n']}"

        args = batch.build_parser().parse_args(
            ["--config", str(cfg_path), "--from", "2026-12-07", "--to", "2026-12-09", "--commit"]
        )
        with (
            patch.object(batch, "LarkCLI", return_value=self._mock_cli()),
            patch.object(batch, "preflight", return_value={"user_name": "tester"}) as preflight_mock,
            patch.object(batch, "resolve_customer", side_effect=fake_resolve) as resolve_mock,
            patch.object(batch, "create_record", side_effect=fake_create),
            patch.object(batch, "upload_attachment"),
            patch.object(batch, "verify_uploaded", side_effect=["KLFv1", "KLFv2", "KLFv3"]),
        ):
            _, report = batch.execute(args)
            self.assertTrue(report["ok"], report)
            self.assertEqual(report["date"], "2026-12-07..2026-12-09")
            self.assertEqual(report["dates"], ["2026-12-07", "2026-12-08", "2026-12-09"])
            self.assertEqual(preflight_mock.call_count, 1)
            # 客户甲 appears on 12.7 and 12.8, resolved only once + 客户乙 once = 2
            self.assertEqual(resolve_mock.call_count, 2)
            self.assertEqual(report["summary"]["results"]["uploaded_now"], 3)
            self.assertIn("ranges", Path(report["report_path"]).parts)

        # Verify usage_report aggregates multi-day range logs accurately for full range and single day
        log_dir = self.root / "logs"
        full_reports = usage_report.read_reports(
            log_dir, usage_report.parse_date("2026-12-07"), usage_report.parse_date("2026-12-09")
        )
        full_summary = usage_report.build_report(
            full_reports, usage_report.parse_date("2026-12-07"), usage_report.parse_date("2026-12-09"), log_dir
        )
        self.assertEqual(full_summary["uploads"]["videos"], 3)
        self.assertEqual([d["videos"] for d in full_summary["daily"]], [1, 1, 1])

        day7_reports = usage_report.read_reports(
            log_dir, usage_report.parse_date("2026-12-07"), usage_report.parse_date("2026-12-07")
        )
        day7_summary = usage_report.build_report(
            day7_reports, usage_report.parse_date("2026-12-07"), usage_report.parse_date("2026-12-07"), log_dir
        )
        self.assertEqual(day7_summary["uploads"]["videos"], 1)

    def test_date_range_validation_errors(self):
        cfg_path, _ = self._config()
        bad_arg_sets = [
            (["--config", str(cfg_path), "--date", "2026-12-07", "--from", "2026-12-07", "--to", "2026-12-09"], "conflicting_date_options"),
            (["--config", str(cfg_path), "--from", "2026-12-07"], "incomplete_date_range"),
            (["--config", str(cfg_path), "--from", "2026-12-09", "--to", "2026-12-07"], "invalid_date_range"),
            (["--config", str(cfg_path), "--from", "2026-11-01", "--to", "2026-12-10"], "date_range_too_large"),
            (
                ["--config", str(cfg_path), "--from", "2026-12-07", "--to", "2026-12-09", "--folder", str(self.root), "--customer", "客户甲"],
                "folder_with_date_range",
            ),
        ]
        for argv, expected_code in bad_arg_sets:
            with self.subTest(expected_code=expected_code):
                args = batch.build_parser().parse_args(argv)
                with self.assertRaises(batch.WorkflowError) as caught:
                    batch.execute(args)
                self.assertEqual(caught.exception.code, expected_code)

    def test_align_folder_date_writes_completed_at_and_binds_review_token(self):
        self._video("media/客户甲/12.7/1.mp4", b"aligned-video")
        cfg_path, cfg = self._config()

        # Verify review token changes when align_folder_date toggles
        base_report = {
            "date": "2026-12-07",
            "root": str(self.root / "media"),
            "align_folder_date": False,
            "files": [{"file_name": "1.mp4", "path": "p", "folder_date": "2026-12-07", "size_bytes": 13, "sha256": "abc", "state": "new", "customer_record_id": "r1"}],
        }
        aligned_report = copy.deepcopy(base_report)
        aligned_report["align_folder_date"] = True
        self.assertNotEqual(
            rules.review_batch(base_report, cfg)["token"],
            rules.review_batch(aligned_report, cfg)["token"],
        )

        # Verify create_record sends fldwKWYTeV in the single record-upsert JSON
        cli = MagicMock()
        cli.run.return_value = {"ok": True, "data": {"created": True, "record": {"record_id_list": ["rec-aligned-1"]}}}
        rec_id = batch.create_record(cli, cfg, "rec-cust-1", completed_at="2026-12-07 00:00")
        self.assertEqual(rec_id, "rec-aligned-1")
        upsert_argv = cli.run.call_args.args[0]
        sent_json = json.loads(upsert_argv[upsert_argv.index("--json") + 1])
        self.assertEqual(sent_json["fldxjbcxXu"], [{"id": "rec-cust-1"}])
        self.assertEqual(sent_json["fldwKWYTeV"], "2026-12-07 00:00")

        # Verify end-to-end execution passes require_completed_at and expected_completed_date
        args = batch.build_parser().parse_args(
            ["--config", str(cfg_path), "--date", "2026-12-07", "--align-folder-date", "--commit"]
        )
        with (
            patch.object(batch, "LarkCLI", return_value=self._mock_cli()),
            patch.object(batch, "preflight", return_value={"user_name": "tester"}) as preflight_mock,
            patch.object(
                batch,
                "resolve_customer",
                return_value=({"record_id": "rec-cust-1", "contract_no": "TEST-001", "customer_name": "客户甲"}, False),
            ),
            patch.object(batch, "create_record", return_value="rec-aligned-1") as create_mock,
            patch.object(batch, "upload_attachment"),
            patch.object(batch, "verify_uploaded", return_value="KLFv8888") as verify_mock,
        ):
            _, report = batch.execute(args)
            self.assertTrue(report["ok"], report)
            self.assertTrue(report["align_folder_date"])
            self.assertEqual(preflight_mock.call_args.kwargs.get("require_completed_at"), True)
            self.assertEqual(create_mock.call_args.kwargs.get("completed_at"), "2026-12-07 00:00")
            self.assertEqual(verify_mock.call_args.kwargs.get("expected_completed_date"), "2026-12-07")

    def test_multi_agent_explicit_platforms_and_sync_all_installed(self):
        for platform in ("workbuddy", "deepseek", "harness", "custom"):
            with self.assertRaises(installer.InstallError):
                installer.default_destination(platform)

        fake_home = self.root / "home"
        ws = self.root / "workspace"
        codex_dest = fake_home / ".codex/skills/lark-ttoc-video-intake"
        ws_dest = ws / ".agents/skills/lark-ttoc-video-intake"
        for target in (codex_dest, ws_dest):
            target.mkdir(parents=True, exist_ok=True)
            (target / "SKILL.md").write_text("name: lark-ttoc-video-intake\n", encoding="utf-8")
            (target / "VERSION").write_text("1.6.8\n", encoding="utf-8")
            (target / "scripts").mkdir(exist_ok=True)

        with (
            patch.object(installer.Path, "home", return_value=fake_home),
            patch.dict(os.environ, {"CODEX_HOME": str(fake_home / ".codex")}, clear=False),
        ):
            args = installer.build_parser().parse_args(
                ["--source", str(SCRIPTS.parent), "--all-installed", "--workspace", str(ws), "--dry-run", "--json"]
            )
            res = installer.sync_all_installed(args)
            self.assertTrue(res["ok"])
            self.assertEqual(res["status"], "would_sync")
            self.assertEqual(res["target_count"], 2)
            dests = {Path(item["destination"]).resolve() for item in res["targets"]}
            self.assertEqual(dests, {codex_dest.resolve(), ws_dest.resolve()})

    @unittest.skipUnless(os.name == "nt", "Windows runtime script")
    def test_prepare_runtime_dry_run_points_to_v1_0_100(self):
        script = SCRIPTS / "prepare_runtime.ps1"
        env = dict(os.environ, LOCALAPPDATA=str(self.root / "localapp"))
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-DryRun"],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertIn("v1.0.100", data["CLI"])
        self.assertFalse((self.root / "localapp").exists())


if __name__ == "__main__":
    unittest.main()
