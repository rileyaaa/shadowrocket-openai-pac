"""The offline renderer must preserve the entire audited v2rayN matrix."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_release_end_to_end as fixtures

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build
import build_v2rayn_dual as dual
import release_integrity as ri
import route_semantics as routes
import run_dual


class DualTests(unittest.TestCase):
    def test_all_conditions_and_policy_boundaries(self):
        single = json.loads((ROOT / ri.V2_FILES[0]).read_bytes())
        names = ('AI fixture', 'ordinary fixture')
        bound = dual.bind(single, names)
        routes.verify_dual(single, bound, names)
        self.assertEqual(single, json.loads((ROOT / ri.V2_FILES[0]).read_bytes()))
        self.assertEqual(len(single), len(bound))
        overlay = []
        for original, row in zip(single, bound):
            tag = original['outboundTag']
            if tag == 'proxy':
                tag = names[int(original['remarks'].startswith(('Johnshall', 'Custom ordinary / ')))]
            self.assertEqual(row, dict(original, outboundTag=tag))
            if original['remarks'].startswith('Custom '):
                for value in original['domain']:
                    self.assertRegex(value, r'^(?:(?:full|domain):[a-z0-9.-]+|regexp:\^\.\*\\\.[a-z0-9.\\-]+\$)$')
                self.assertEqual(tag, names[0] if original['remarks'] == 'Custom AI / proxy' else names[1])
            elif tag == names[0]:
                overlay.append((row.get('domain', []), tag))
        routes.require_hosts(overlay, names[0])
        routes.require_isolation(overlay, [], routes.PROTECTED_HOSTS)
        self.assertEqual(routes.first_domain(overlay, 'bitbrowser.cn'), names[0])
        self.assertEqual(routes.first_domain(overlay, 'api.statsig.com'), names[0])
        self.assertTrue(any('BitBrowser.exe' in r.get('process', []) and r['outboundTag'] == names[0]
                            for r in bound))
        self.assertTrue(any(r.get('ip') and r['outboundTag'] == names[0] for r in bound))
        self.assertEqual(bound[:2], single[:2])
        self.assertEqual(bound[-1], single[-1])
        for bad in (bound[::-1], bound[:-1], [dict(bound[0], enabled=1)] + bound[1:]):
            with self.assertRaises(ValueError):
                routes.verify_dual(single, bad, names)
        with self.assertRaises(ValueError):
            dual.bind([dict(remarks='unknown', outboundTag='proxy')], names)

    def test_settings_are_independent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / 'config/user-settings.json'
            p.parent.mkdir()
            legacy = dict(openai_node_name='SR1', johnshall_proxy_node_name='SR2')
            for invalid in [None, 123, '', ' ', ' a', 'a\nB', 'a\x00b', 'Proxy', 'DIRECT',
                            'Block', 'remark:a', 'https://example.test', 'nODE']:
                config = dict(legacy, v2rayn_proxy_node_name='Node')
                if invalid is not None:
                    config['v2rayn_ai_node_name'] = invalid
                p.write_text(json.dumps(config), encoding='utf-8-sig')
                self.assertEqual(build.load_settings(p), legacy)
                with self.assertRaises(ValueError):
                    dual.node_names(root)
            config['v2rayn_ai_node_name'] = 'AI 🇹🇼'
            p.write_text(json.dumps(config), encoding='utf-8-sig')
            self.assertEqual(dual.node_names(root), ('AI 🇹🇼', 'Node'))

    def test_duplicate_remark_keys_block_only_the_affected_client(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / 'config/user-settings.json'
            p.parent.mkdir()
            cfg = dict(openai_node_name='SR1', johnshall_proxy_node_name='SR2',
                       v2rayn_ai_node_name='PC1', v2rayn_proxy_node_name='PC2')
            for key in cfg:
                p.write_text(json.dumps(cfg)[:-1] + ', "' + key + '": "other"}', encoding='utf-8')
                if key.startswith('v2rayn_'):
                    self.assertEqual(build.load_settings(p)['openai_node_name'], 'SR1')
                    with self.assertRaisesRegex(ValueError, 'Duplicate'):
                        dual.node_names(root)
                else:
                    self.assertEqual(dual.node_names(root), ('PC1', 'PC2'))
                    with self.assertRaisesRegex(ValueError, 'Duplicate'):
                        build.load_settings(p)

    def test_dispatch_one_upstream_build_and_isolated_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            def execute(label, command, **kwargs):
                return dict(exit_code=int(label == 'Offline dual rendering'), error='')
            with patch.object(run_dual, 'execute', side_effect=execute) as calls, \
                 patch.object(sys, 'argv', ['run', '--work-dir', tmp]):
                run_dual.main()
            cmds = [c.args[1][1] for c in calls.call_args_list if '--domain-only' not in c.args[1]]
            self.assertEqual(sum('--domain-only' in c.args[1] for c in calls.call_args_list), 1)
            for script in ('build_ai_shadowrocket', 'build_v2rayn', 'build_v2rayn_dual'):
                self.assertEqual(cmds.count('scripts/' + script + '.py'), 1)
            status = json.loads((Path(tmp) / 'dual-status.json').read_text())
            self.assertEqual([status[k]['exit_code'] for k in ri.RELEASE_FILES], [0, 0, 1, 0])

    def test_first_release_replay_failure_corruption_and_stale(self):
        f = fixtures.ReleaseEndToEndTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        settings = f.work / 'config/user-settings.json'
        original = json.loads(settings.read_text(encoding='utf-8-sig'))
        cfg = dict(original, v2rayn_ai_node_name='AI', v2rayn_proxy_node_name='Normal')
        f.write_json(settings, cfg)
        f.command('git', 'add', 'config/user-settings.json')
        f.command('git', 'commit', '-m', 'migrate two settings')
        f.command('git', 'push', 'origin', 'HEAD:main')
        name, = ri.DUAL_FILES

        def build_three(label, fail=False):
            path = f.build_pair(label)
            status = f.read_json(path)
            out = path.parent / 'dual.json'
            status['reports']['v2rayn_dual'] = str(out)
            # Forbid network access even when a real local upstream is available.
            code = ('import sys,runpy;sys.path.insert(0,"scripts");'
                    'sys.addaudithook(lambda event,args: sys.exit(91) if event=="socket.connect" else None);'
                    'runpy.run_module("build_v2rayn_dual",run_name="__main__")')
            result = f.command(sys.executable, '-B', '-c', code, '--source-report',
                               status['reports']['v2rayn'], '--report-file', str(out), ok=not fail)
            self.assertEqual(result.returncode, int(fail))
            status['v2rayn_dual'] = dict(exit_code=result.returncode, error=result.stderr[-150:])
            f.write_json(path, status)
            return path, out

        first, _ = build_three('first')
        published = f.publish(first)
        # Existing three-report snapshots must still publish after migration.
        for files in (ri.SHADOW_AI_FILES, ri.V2_FILES, ri.DUAL_FILES):
            self.assertIn(files[0], published['publish']['changed_files'])
        saved = f.remote_text(name)
        message = f.notify(first)
        for title in ('Shadowrocket', 'v2rayN 单节点', 'v2rayN 双节点'):
            self.assertEqual(message.count(title + '：✅ 已更新'), 1)
        f.receipts(first)
        self.assertEqual(len(json.loads(f.remote_text('data/routing-conflicts.json'))['delivered']), 1)
        repeat, _ = build_three('repeat')
        self.assertEqual(f.publish(repeat)['publish']['state'], 'unchanged')
        self.assertEqual(f.notify(repeat).count('✅ 无变化'), 3)
        f.write_json(settings, original)
        failed, _ = build_three('missing', fail=True)
        self.assertEqual((f.work / name).read_text(), saved)
        self.assertTrue(f.publish(failed)['publish']['success'])
        self.assertIn('部分成功', f.notify(failed))
        f.write_json(settings, cfg)
        with (f.fixtures / 'upstream.conf').open('r+') as stream:
            content = stream.read().replace('proxy0.example', 'changed.example')
            stream.seek(0)
            stream.write(content)
        for forged in (False, True):
            bad, report_path = build_three('corrupt' + str(forged))
            rows = f.read_json(f.work / name)
            rows[0]['outboundTag'] = 'Normal'
            (f.work / name).write_bytes(dual.json_bytes(rows))
            if forged:
                report = f.read_json(report_path)
                report['artifact_sha256'][name] = hashlib.sha256((f.work / name).read_bytes()).hexdigest()
                self.assertEqual(report['statistics']['json_bytes'], (f.work / name).stat().st_size)
                f.write_json(report_path, report)
            outcome = f.publish(bad)
            self.assertNotEqual(outcome['v2rayn_dual']['exit_code'], 0)
            self.assertIn('Dual route mismatch' if forged else 'digest mismatch', outcome['v2rayn_dual']['error'])
            self.assertEqual(f.remote_text(name), saved)
            if not forged:
                for files in (ri.SHADOW_AI_FILES, ri.V2_FILES):
                    self.assertIn(files[0], outcome['publish']['changed_files'])
        pending, _ = build_three('stale')
        f.command('git', 'commit', '--allow-empty', '-m', 'advance')
        f.command('git', 'push', 'origin', 'HEAD:main')
        f.command('git', 'reset', '--soft', 'HEAD~1')
        self.assertEqual(f.publish(pending)['publish']['state'], 'stale')
        self.assertEqual(f.remote_text(name), saved)
