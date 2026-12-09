"""Offline regression coverage for fail-closed inputs and accurate delivery reporting."""
import contextlib
import io
import os
import subprocess
import json
from pathlib import Path
import sys
import tempfile
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build
import notify_combined
import notify_telegram
import persist_receipts
import publish_dual
import review_queue
import run_dual
import test_groups


class RobustnessTests(unittest.TestCase):
    def test_publish_requires_valid_rejection_policy_but_reminders_can_degrade(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/'config').mkdir()
            policy = root/'config/review-decisions.json'
            for bad in (None, '{bad-json', '{"version":true}'):
                if bad is not None:
                    policy.write_text(bad)
                with self.subTest(bad=bad):
                    with self.assertRaises((ValueError, FileNotFoundError)):
                        build.check_openai_rejections(['DOMAIN,fixture.test'], root)
                    _, warnings = review_queue.load_policy(policy, review_queue.today())
                    self.assertTrue(warnings)
            policy.write_text(json.dumps(review_queue.default_policy()))
            build.check_openai_rejections(['DOMAIN,fixture.test'], root)

    def test_unknown_typed_columns_are_not_silently_approved(self):
        valid = ['DOMAIN,node%d.example.test' % i for i in range(10)]
        unknown = [valid[0] + ',opaque', valid[1] + ',', 'DOMAIN,b.example.test,x,y']
        unparsed = []
        self.assertEqual(build.parse_domain_list('\n'.join(valid+unknown), 'typed', unparsed=unparsed), valid)
        self.assertEqual(unparsed, unknown)

    def test_failed_import_reaches_its_owning_group(self):
        for module, owner in [('test_ai_docs','docs'), ('test_ai_shadowrocket','shadowrocket'),
                              ('test_v2rayn','v2rayn'), ('test_build','shared'),
                              ('test_shared_publication','shared'), ('unknown','shared')]:
            self.assertEqual(test_groups.group_for('unittest.loader._FailedTest.' + module), owner)

    def test_deadline_is_a_build_result_not_a_parent_exception(self):
        result = run_dual.execute('fixture', [sys.executable, '-c', 'import time; time.sleep(10)'], timeout=.05)
        self.assertEqual(result['exit_code'], 124)

    def test_bounded_parallel_diagnostics_keep_both_tails(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = run_dual.execute('both noisy pipes', [sys.executable, '-c',
                "import sys; sys.stdout.buffer.write(b'begin-out ' + b'x'*20_000_000 + b' end-out');"
                "sys.stderr.buffer.write(b'begin-err ' + b'y'*20_000_000 + b' end-err')"], timeout=10)
        self.assertEqual(result['exit_code'], 0)
        text = output.getvalue()
        self.assertLess(len(text), 25_000)
        for expected in (' end-out', ' end-err', '::stop-commands::'):
            self.assertIn(expected, text)
        self.assertNotIn('begin-out', text)
        self.assertNotIn('begin-err', text)

    @unittest.skipUnless(os.name == 'posix', 'Actions runs on POSIX')
    def test_parent_exit_with_child_holding_pipe_obeys_deadline(self):
        result = run_dual.execute('held pipe', [sys.executable, '-c',
            "import subprocess,sys; subprocess.Popen([sys.executable,'-c','import time; time.sleep(10)'])"],
            timeout=.5)
        self.assertEqual(result['exit_code'], 124)

    def test_git_timeout_is_explicit_and_non_interactive(self):
        with patch.object(publish_dual.subprocess, 'run',
                          side_effect=subprocess.TimeoutExpired('git', 60)) as mocked:
            with self.assertRaisesRegex(publish_dual.GitTimeout, 'time limit'):
                publish_dual.git('ls-remote', 'fixture')
            self.assertEqual(mocked.call_args.kwargs['timeout'], 60)
            self.assertEqual(mocked.call_args.kwargs['env']['GIT_TERMINAL_PROMPT'], '0')

    def test_push_timeout_is_not_reported_as_definite_success_or_failure(self):
        from types import SimpleNamespace
        key = 'shadowrocket_ai'
        with tempfile.TemporaryDirectory() as d:
            state = Path(d)/'status'
            state.write_text(json.dumps({key: {'exit_code':0}}))
            def fake_git(*args):
                if args[0] == 'push':
                    raise publish_dual.GitTimeout('fixture')
                return SimpleNamespace(stdout={'diff':'Shadowrocket_Johnshall_AI.conf',
                                                'rev-parse':'fixture-sha'}.get(args[0], ''))
            with patch.object(publish_dual, 'git', side_effect=fake_git) as git, \
                 patch.object(publish_dual, 'remote_head', return_value='fixture-sha'), \
                 patch.object(publish_dual, 'validate_release', return_value={}), \
                 patch.dict('os.environ', {'GITHUB_REF':'refs/heads/main'}):
                publish_dual.publish(state)
                self.assertEqual(sum(call.args[0] == 'push' for call in git.call_args_list), 1)
            pub = json.loads(state.read_text())['publish']
            self.assertEqual(pub['state'], 'pushed_unverified')
            self.assertFalse(pub['success'])
            self.assertIn('delivery is unknown',pub['error'])

    def test_telegram_oversized_response_is_not_a_delivery_receipt(self):
        huge = b'{"ok": true}' + b' ' * 65536
        with patch.object(notify_telegram.urllib.request, 'urlopen',
                          return_value=io.BytesIO(huge)) as request:
            with self.assertRaises(notify_telegram.DeliveryUnknown):
                notify_telegram.send('fixture','fixture','fixture')
            self.assertEqual(request.call_count, 1)

    def test_interrupted_run_checkpoints_verified_sibling(self):
        with tempfile.TemporaryDirectory() as d:
            def stop_at_v2(label, *args, **kwargs):
                if label.endswith(': v2rayn'):
                    raise KeyboardInterrupt()
                return {'exit_code': 0, 'error': ''}
            with patch.object(run_dual, 'execute', side_effect=stop_at_v2), \
                 patch.object(sys, 'argv', ['run', '--work-dir', d]), self.assertRaises(KeyboardInterrupt):
                run_dual.main()
            status = json.loads((Path(d)/'dual-status.json').read_text())
            self.assertEqual(status['shadowrocket_ai']['exit_code'], 0)
            self.assertNotEqual(status['v2rayn']['exit_code'], 0)
            self.assertNotEqual(status['official_docs']['exit_code'], 0)

    def test_mixed_push_uncertainty_never_labels_excluded_client_as_pushed(self):
        state = {'shadowrocket_ai': {'exit_code': 0}, 'v2rayn': {'exit_code': 1, 'error': 'fixture'},
                 'publish': {'success': False, 'state': 'pushed_unverified',
                             'changed_files':['Shadowrocket_Johnshall_AI.conf']}}
        report = {'build_success':True,'config_changed':True,'statistics':{'sample':1}}
        for compact in (False, True):
            text = notify_combined.emit_message(state,report,None,when='now',event='push',run_url='',compact=compact)
            if compact:
                self.assertIn('Shadowrocket：⚠️ 推送结果待核对', text)
                self.assertIn('v2rayN：❌ 构建失败，保留旧版', text)
            else:
                self.assertIn('配置：本次构建失败，保留上一次已发布版本', text)

    def test_receipt_fast_forward_verifies_ancestry_and_does_not_retry_push(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as d:
            state = Path(d)/'status'
            state.write_text(json.dumps({'publish': {'success': True},
                                         'receipt_files': ['data/routing-conflicts.json']}))
            def fake_git(*args):
                result = {('diff','--cached','--name-only'):'data/routing-conflicts.json',
                          ('rev-parse','HEAD'):'our-receipt'}.get(args, '')
                return SimpleNamespace(stdout=result)
            with patch.object(persist_receipts, 'git', side_effect=fake_git) as git, \
                 patch.object(persist_receipts, 'remote_head',
                              side_effect=['our-receipt','our-receipt','next']), \
                 patch.object(persist_receipts, 'verify_remote_ancestor') as verify, \
                 patch.dict('os.environ', {'GITHUB_REF':'refs/heads/main'}):
                persist_receipts.persist(state)
                verify.assert_called_once_with('our-receipt','next')
                self.assertEqual(sum(call.args[0] == 'push' for call in git.call_args_list), 1)

    def test_telegram_honours_retry_after_and_never_repeats_uncertain_post(self):
        def limited(seconds):
            body = io.BytesIO(json.dumps({'parameters': {'retry_after': seconds}}).encode())
            return HTTPError('https://invalid.invalid', 429, 'fixture', {}, body)
        with patch.object(notify_telegram.urllib.request, 'urlopen',
                          side_effect=[limited(9), io.BytesIO(b'{"ok": true}')]) as send, \
             patch.object(notify_telegram.time, 'sleep') as wait:
            notify_telegram.send('fixture','fixture','fixture')
            wait.assert_called_once_with(9)
            self.assertEqual(send.call_count, 2)
        for error, expected in ((limited(1000), RuntimeError),
                                (TimeoutError('lost reply'), notify_telegram.DeliveryUnknown),
                                (HTTPError('https://invalid.invalid', 502, 'fixture', {}, io.BytesIO()),
                                 notify_telegram.DeliveryUnknown)):
            with patch.object(notify_telegram.urllib.request, 'urlopen',side_effect=error) as send, \
                 patch.object(notify_telegram.time, 'sleep') as wait, self.assertRaises(expected):
                try:
                    notify_telegram.send('fixture','fixture','fixture')
                finally:
                    self.assertEqual(send.call_count, 1)
                    wait.assert_not_called()
