"""Fourth subscription: remove only the process override, keep every other match."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_release_end_to_end as fixtures

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_v2rayn_dual as dual
import release_integrity as ri
import route_semantics as routes
import run_dual


class DomainTests(unittest.TestCase):
    def test_domain_parity_and_priority(self):
        single = json.loads((ROOT / ri.V2_FILES[0]).read_bytes())
        names = ('AI', 'ordinary')
        full = dual.bind(single, names)
        result = dual.bind(single, names, domain_only=True)
        self.assertEqual(result, [r for r in full if 'process' not in r])
        self.assertFalse(any('process' in r for r in result))
        routes.verify_dual(single, result, names, domain_only=True)
        for bad in (full, result[:-1], list(reversed(result)),
                    [dict(result[0], process=['BitBrowser.exe'])] + result[1:]):
            with self.assertRaises(ValueError):
                routes.verify_dual(single, bad, names, domain_only=True)
        layers = [(r['domain'], r['outboundTag']) for r in result if 'domain' in r]
        for host in ('bitbrowser.cn', 'www.bitbrowser.net', 'bitbrowser.ru', 'ip-api.com',
                     'chatgpt.com', 'api.anthropic.com', 'gemini.google.com'):
            self.assertEqual(routes.first_domain(layers, host), 'AI', host)
        self.assertEqual(routes.first_domain(layers, 'localhost'), 'direct')
        # Check automatic approval scope independently of explicit user decisions.
        custom = [(row['domain'], row['outboundTag']) for row in result
                  if row['remarks'].startswith('Custom ')]
        overlay = [(row['domain'], 'AI') for row in result
                   if row['outboundTag'] == 'AI' and 'domain' in row
                   and row['remarks'] != 'Custom AI / proxy']
        routes.require_isolation(overlay, [], routes.PROTECTED_HOSTS)
        for host in ('www.google.com', 'api.ipify.org', 'www.baidu.com', 'mail.google.com'):
            self.assertNotEqual(routes.first_domain(overlay, host), 'AI')
            self.assertEqual(routes.first_domain(layers, host) == 'AI', routes.first_domain(custom, host) == 'AI')
        self.assertEqual(result[-1], single[-1])

    def test_normal_services_and_shadow_do_not_inherit_browser_scope(self):
        for host in ('bitbrowser.cn', 'bitbrowser.net', 'bitbrowser.ru', 'ip-api.com', 'todetect.net'):
            with self.assertRaises(ValueError):
                routes.require_isolation([(['domain:' + host], 'AI')], [], routes.SHADOW_ONLY_PROTECTED)
        for host in ('github.com', 'hcaptcha.com', 'apis.google.com', 'api.ipify.org'):
            with self.assertRaises(ValueError):
                routes.require_isolation([(['full:' + host], 'AI')], [], routes.PROTECTED_HOSTS)

    def test_regression_failure_blocks_only_fourth(self):
        def execute(label, command, **kwargs):
            return dict(exit_code=int(label == 'Offline regression: v2rayn_domain'), error='')
        with tempfile.TemporaryDirectory() as tmp, patch.object(run_dual, 'execute', side_effect=execute) as calls, \
                patch.object(sys, 'argv', ['run', '--work-dir', tmp]):
            run_dual.main()
            self.assertFalse(any('--domain-only' in c.args[1] for c in calls.call_args_list))
            state = json.loads((Path(tmp) / 'dual-status.json').read_text())
            self.assertEqual([state[k]['exit_code'] for k in ri.RELEASE_FILES], [0, 0, 0, 1])

    def test_four_releases_replay_and_isolation(self):
        f = fixtures.ReleaseEndToEndTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        p = f.work / 'config/user-settings.json'
        settings = json.loads(p.read_text(encoding='utf-8-sig'))
        f.write_json(p, dict(settings, v2rayn_ai_node_name='AI', v2rayn_proxy_node_name='Ordinary'))
        f.command('git', 'add', 'config/user-settings.json')
        f.command('git', 'commit', '-m', 'settings')
        f.command('git', 'push', 'origin', 'HEAD:main')

        # Use fixed inputs so changing the live custom rules remains possible.
        pc_hosts = ('www.gstatic.com', 'fonts.gstatic.com', 'hatch.metaaivm.com')
        (f.work / 'config/custom-proxy.rules').write_text(
            '[ai]\n+.muse.ai\n[ai-v2rayn]\n' + '\n'.join(pc_hosts) + '\n', encoding='utf-8')
        # Simulate ordinary Google and Meta service routes in the offline release.
        source = f.fixtures / 'upstream.conf'
        source.write_text(source.read_text().replace('[Rule]\n', '[Rule]\n' + ''.join(
            'DOMAIN-SUFFIX,' + suffix + ',Proxy\n' for suffix in (
                'google.com', 'googleapis.com', 'gstatic.com', 'googleusercontent.com',
                'facebook.com', 'instagram.com', 'metaaivm.com'))), encoding='utf-8')

        def build_four(label):
            path = f.build_pair(label)
            state = f.read_json(path)
            for key in ri.FIXED_VARIANTS:
                out = path.parent / (key + '.json')
                flags = ['--domain-only'] if key == 'v2rayn_domain' else []
                code = ('import sys,runpy;sys.path.insert(0,"scripts");'
                        'sys.addaudithook(lambda e,a:sys.exit(91) if e=="socket.connect" else None);'
                        'runpy.run_module("build_v2rayn_dual",run_name="__main__")')
                f.command(sys.executable, '-B', '-c', code, '--source-report', state['reports']['v2rayn'],
                          '--report-file', str(out), *flags)
                state['reports'][key] = str(out)
                state[key] = dict(exit_code=0, error='')
            f.write_json(path, state)
            return path

        name, = ri.DOMAIN_FILES
        first = build_four('fresh')
        published = f.publish(first)
        for paths in ri.RELEASE_FILES.values():
            self.assertIn(paths[0], published['publish']['changed_files'])
        self.assertEqual(f.notify(first).count('✅ 已更新'), 4)
        f.receipts(first)
        saved = f.remote_text(name)
        full = json.loads(f.remote_text(ri.DUAL_FILES[0]))
        self.assertEqual(json.loads(saved), [r for r in full if 'process' not in r])

        def match(rows, host, proc):
            for row in rows:
                if proc in row.get('process', []) or any(
                        routes.domain_match(value, host) for value in row.get('domain', [])):
                    return row['outboundTag']
            return rows[-1]['outboundTag']

        mobile = f.remote_text(ri.SHADOW_AI_FILES[0])
        single = json.loads(f.remote_text(ri.V2_FILES[0]))
        domain_only = json.loads(saved)
        for host in pc_hosts:
            self.assertNotIn('DOMAIN,' + host + ',', mobile)
            self.assertEqual(match(single, host, 'chrome.exe'), 'proxy', host)
            for rows in (full, domain_only):
                self.assertEqual(match(rows, host, 'chrome.exe'), 'AI', host)
                self.assertTrue(any('full:' + host in row.get('domain', []) and
                                    row['outboundTag'] == 'AI' for row in rows))
        ordinary = ('accounts.google.com', 'maps.gstatic.com', 'ssl.gstatic.com',
                    'child.www.gstatic.com', 'child.fonts.gstatic.com', 'fonts.googleapis.com',
                    'metaaivm.com', 'other.metaaivm.com', 'sub.hatch.metaaivm.com',
                    'lh3.googleusercontent.com', 'drive.google.com', 'mail.google.com',
                    'www.facebook.com', 'www.instagram.com', 'other.stitch.google.com',
                    'other.geminiweb-pa.googleapis.com')
        for host in ordinary:
            self.assertEqual(match(full, host, 'chrome.exe'), 'Ordinary', host)
            self.assertEqual(match(full, host, 'BitBrowser.exe'), 'AI', host)
            self.assertEqual(match(domain_only, host, 'BitBrowser.exe'), 'Ordinary', host)
        for host in (*routes.GOOGLE_AI_HOSTS, 'gemini.google.com', 'api.statsig.com',
                     'ip-api.com', 'todetect.net'):
            self.assertEqual(match(full, host, 'msedge.exe'), 'AI', host)
        self.assertEqual(match(full, 'ad1.example', 'BitBrowser.exe'), 'block')
        self.assertEqual(match(full, 'localhost', 'BitBrowser.exe'), 'direct')
        for host in ('docs.statsig.com', 'console.statsig.com', 'www.statsig.com'):
            self.assertEqual(match(full, host, 'chrome.exe'), 'direct', host)
        openai = [value for row in full if row['remarks'].startswith('OpenAI reviewed')
                  for value in row['domain']]
        self.assertEqual(len(openai), len(set(openai)))
        self.assertEqual(len(json.loads(f.remote_text('data/routing-conflicts.json'))['delivered']), 1)
        replay = build_four('stable')
        self.assertEqual(f.publish(replay)['publish']['state'], 'unchanged')
        self.assertEqual(f.notify(replay).count('✅ 无变化'), 4)
        bad = build_four('tampered')
        rows = f.read_json(f.work / name)
        rows[0]['outboundTag'] = 'Reject'
        (f.work / name).write_bytes(dual.json_bytes(rows))
        report_path = Path(f.read_json(bad)['reports']['v2rayn_domain'])
        report = f.read_json(report_path)
        self.assertEqual(report['statistics']['process_rules'], 0)
        report['artifact_sha256'][name] = ri.digest(f.work / name)
        f.write_json(report_path, report)
        state = f.publish(bad)
        self.assertIn('Dual route mismatch', state['v2rayn_domain']['error'])
        self.assertEqual(f.remote_text(name), saved)
        self.assertEqual([state[k]['exit_code'] for k in ri.RELEASE_FILES], [0, 0, 0, 1])
        self.assertIn('部分成功', f.notify(bad))
        self.assertEqual(f.command(sys.executable, '-B', 'scripts/publish_dual.py',
                                   '--status-file', str(bad), '--check', ok=False).returncode, 1)
