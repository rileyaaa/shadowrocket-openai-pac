"""Shared publication and delivery contracts must stay discoverable if a client fails import."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import publish_dual as publish
import notify_combined as notify


class SafetyTests(unittest.TestCase):
    def setUp(self):
        # Unit tests simulate a legitimate main release rather than PR CI.
        env = patch.dict('os.environ', {'GITHUB_REF': 'refs/heads/main'})
        env.start()
        self.addCleanup(env.stop)

    def test_publish_rejects_non_main(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'status.json'
            path.write_text(json.dumps({'shadowrocket_ai': {'exit_code': 0},
                                        'v2rayn': {'exit_code': 0}}))
            with patch.dict('os.environ', {'GITHUB_ACTIONS': 'true',
                                           'GITHUB_REF': 'refs/heads/test'}):
                with patch.object(publish, 'git') as git:
                    publish.publish(path)
                    git.assert_not_called()
            self.assertIn('Refusing publish outside refs/heads/main',
                          json.loads(path.read_text())['publish']['error'])

    def test_both_success_both_fail_and_partial_failure_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'status.json'
            for shadow, v2, publish_good in ((0, 0, True), (1, 0, True), (0, 1, True),
                                             (1, 1, True), (0, 0, False)):
                path.write_text(json.dumps({'shadowrocket_ai': {'exit_code': shadow},
                                            'v2rayn': {'exit_code': v2},
                                            'publish': {'success': publish_good}}))
                self.assertEqual(publish.check(path), 0 if (shadow, v2, publish_good) == (0, 0, True) else 1)

    def test_no_change_no_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'status.json'
            path.write_text(json.dumps({'shadowrocket_ai': {'exit_code': 0},
                                        'v2rayn': {'exit_code': 0}}))
            calls = []
            def fake_git(*args):
                calls.append(args)
                return type('R', (), {'stdout': ''})()
            with patch.object(publish, 'remote_head', return_value=''), patch.object(publish, 'validate_release', return_value={}), patch.object(publish, 'git', side_effect=fake_git):
                publish.publish(path)
            self.assertTrue(json.loads(path.read_text())['publish']['success'])
            self.assertFalse(any(call[0] == 'commit' for call in calls))

    def test_git_push_failure_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'status.json'
            path.write_text(json.dumps({'shadowrocket_ai': {'exit_code': 0},
                                        'v2rayn': {'exit_code': 0}}))
            def fake_git(*args):
                if args[0] == 'push':
                    raise RuntimeError('remote rejected push')
                return type('R', (), {'stdout': 'Shadowrocket_Johnshall_AI.conf\n' if args[0] == 'diff' else '1234\n'})()
            with patch.object(publish, 'remote_head', return_value='1234'), patch.object(publish, 'validate_release', return_value={}), patch.object(publish, 'git', side_effect=fake_git):
                publish.publish(path)
            status = json.loads(path.read_text())
            self.assertFalse(status['publish']['success'])
            self.assertIn('remote rejected', status['publish']['error'])

    def test_publisher_rejects_unexpected_staged_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'status.json'
            path.write_text(json.dumps({'shadowrocket_ai': {'exit_code': 0},
                                        'v2rayn': {'exit_code': 0}}))
            def fake_git(*args):
                return type('R', (), {'stdout': 'README.md\n' if args[0] == 'diff' else ''})()
            with patch.object(publish, 'remote_head', return_value=''), patch.object(publish, 'validate_release', return_value={}), patch.object(publish, 'git', side_effect=fake_git):
                publish.publish(path)
            result = json.loads(path.read_text())['publish']
            self.assertFalse(result['success'])
            self.assertIn('Unexpected staged publish paths', result['error'])

    def test_telegram_missing_report_is_not_success(self):
        state = {'shadowrocket_ai': {'exit_code': 0},
                 'v2rayn': {'exit_code': 0},
                 'publish': {'success': True, 'state': 'published'}}
        msg = notify.emit_message(state, None, {}, when='2026-11-23 11:00',
                                  event='schedule', run_url='')
        self.assertIn('总体状态：失败', msg)

    def test_telegram_missing_secret_does_not_ack(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = Path(tmp) / 's.json'
            status.write_text(json.dumps({'shadowrocket_ai': {'exit_code': 0},
                                          'v2rayn': {'exit_code': 1, 'error': 'download failed'},
                                          'reports': {},
                                          'publish': {'success': True, 'state': 'published'}}))
            with patch.dict('os.environ', {'TELEGRAM_BOT_TOKEN': '', 'TELEGRAM_CHAT_ID': ''}):
                with patch.object(notify.review_queue, 'acknowledge') as ack:
                    self.assertEqual(notify.main.__name__, 'main')
                    with patch.object(sys, 'argv', ['notify_combined.py', '--status-file', str(status)]):
                        self.assertEqual(notify.main(), 1)
                    ack.assert_not_called()

    def test_single_telegram_message_sent_even_if_v2_fails(self):
        status = {'shadowrocket_ai': {'exit_code': 0},
                  'v2rayn': {'exit_code': 1, 'error': 'upstream incomplete'},
                  'publish': {'success': True, 'state': 'published',
                              'changed_files': ['Shadowrocket_Johnshall_AI.conf']}}
        shadow = {'config_changed': True, 'statistics': {'johnshall_lines': 120000},
                  'new_excluded_candidates': [], 'review_due_candidates': []}
        msg = notify.emit_message(status, shadow, None, when='2026-11-23 11:00:00',
                                  event='schedule', run_url='https://github.com/example/actions/runs/123')
        self.assertIn('Shadowrocket 小火箭', msg)
        self.assertIn('v2rayN', msg)
        self.assertIn('保留上一次已发布版本', msg)
        self.assertIn('upstream incomplete', msg)
        self.assertIn('2026-11-23', msg)
        self.assertEqual(msg.count('📡 每日代理规则更新报告'), 1)
