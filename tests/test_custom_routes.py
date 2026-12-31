"""Role-based domain lists, including a real offline publication and rename."""
import json
from pathlib import Path
import sys
import unittest

import test_release_end_to_end as fixtures

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import custom_routes as custom
import release_integrity as release
import route_semantics as routes


class CustomRoutesTests(unittest.TestCase):
    def test_default_dedup_and_invalid_values(self):
        self.assertEqual(custom.parse('# inactive\n[ai]\n[proxy]'), {})
        self.assertEqual(custom.parse('Web.Example. # site\nweb.example\n[ai]\napi.example\n'
                                      '[proxy]\nmore.example'),
                         {'web.example':'proxy', 'api.example':'ai', 'more.example':'proxy'})
        for value in ('a.example\n[ai]\nA.EXAMPLE', '[other]', 'http://a.com', 'a.*.example.com',
                      '*', '*.*.example.com', '+.com', '*.co.uk', '+.com.cn', '*.github.io',
                      '*.local', 'domain:*.example.com', 'DOMAIN-WILDCARD,example.com',
                      'full:+.example.com', 'regexp:.*', '*.googleapis.com', 'domain:home.arpa',
                      '+.example.com\n[ai]\nDOMAIN-SUFFIX,example.com',
                      '127.0.0.1', 'host.internal', 'localhost', 'node.local', 'router.lan',
                      'user@host.example', 'a.example:443', 'a..example', 'a.example,proxy',
                      '192.168.0.1/32', 'foo.home.arpa', 'a.example/path'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                custom.parse(value)

    def test_desktop_exact_exceptions(self):
        raw = ('[ai]\n+.muse.ai\n[ai-v2rayn]\nfull:WWW.GSTATIC.COM.\nfonts.gstatic.com\n'
               'DOMAIN,hatch.metaaivm.com\n[proxy]\nsite.example')
        shared = {'+.muse.ai': 'ai', 'site.example': 'proxy'}
        self.assertEqual(custom.parse(raw), shared)
        desktop = custom.parse(raw, v2rayn=True)
        expected = ('www.gstatic.com', 'fonts.gstatic.com', 'hatch.metaaivm.com')
        self.assertEqual(desktop, shared | dict.fromkeys(expected, 'ai'))
        for rule in ('+.gstatic.com', '*.example.org', 'DOMAIN-SUFFIX,metaaivm.com',
                     'domain:www.gstatic.com', 'DOMAIN-WILDCARD,*.example.org', 'site.example'):
            with self.subTest(rule=rule), self.assertRaises(ValueError):
                custom.parse(raw + '\n[ai-v2rayn]\n' + rule, v2rayn=True)
        self.assertNotIn('fonts.gstatic.com', custom.remaining(desktop, ['full:fonts.gstatic.com']))

    def test_shared_cdn_and_hosting_boundaries(self):
        for base in ('run.app', 'web.app', 'firebaseapp.com', 'azureedge.net', 'azurefd.net',
                     'blob.core.windows.net', 'cloudflare.net', 'cdn.cloudflare.net',
                     'fbcdn.net', 'akamaihd.net', 'akamaized.net', 'fastly.net'):
            for prefix in ('+.', '*.', 'domain:', 'DOMAIN-SUFFIX,', 'DOMAIN-WILDCARD,*.'):
                with self.subTest(base=base, prefix=prefix), self.assertRaises(ValueError):
                    custom.parse('[ai]\n' + prefix + base)
            self.assertEqual(custom.parse('app.' + base), {'app.' + base: 'proxy'})

    def test_muse_domain_boundary(self):
        hosts = custom.parse('[ai]\n+.muse.ai')
        layers = [(row['domain'], 'ai') for row in custom.v2_rows(hosts)]
        for host in ('muse.ai', 'www.muse.ai', 'a.b.muse.ai'):
            self.assertEqual(routes.first_domain(layers, host), 'ai', host)
        for host in ('amuse.ai', 'muse.ai.example', 'meta.com', 'facebook.com', 'www.facebook.com',
                     'instagram.com', 'www.instagram.com', 'cdninstagram.com', 'static.fbcdn.net',
                     'whatsapp.com', 'skiv.com'):
            self.assertEqual(routes.first_domain(layers, host), 'direct', host)

    def test_scopes_and_aliases(self):
        rules = custom.parse('DOMAIN,EXAMPLE.org\nfull:example.org.\nDOMAIN-SUFFIX, sample.org\n'
                             'domain:sample.org\n+.sample.org\nDOMAIN-WILDCARD,*.a-b.com\n*.a-b.com')
        self.assertEqual(rules, {'example.org':'proxy', '+.sample.org':'proxy', '*.a-b.com':'proxy'})
        layers = [(row['domain'], 'match') for row in custom.v2_rows(rules)]
        for host in ('example.org', 'sample.org', 'a.sample.org', 'a.b.sample.org',
                     'www.a-b.com', 'x.y.a-b.com'):
            self.assertEqual(routes.first_domain(layers,host), 'match', host)
        for host in ('sub.example.org', 'notsample.org', 'a-b.com', 'xa-b.com', 'a.a-b.com.evil'):
            self.assertEqual(routes.first_domain(layers,host), 'direct', host)

    def test_priority_and_child_ad_guards(self):
        ads = ('DOMAIN-SUFFIX,ads.example.org,Reject-Drop\nDOMAIN,other.org,REJECT\n'
               'DOMAIN,example.org,REJECT\nDOMAIN,ad.example.org,REJECT')
        settings = dict(openai_node_name='A', johnshall_proxy_node_name='P')
        for raw in ('+.example.org\napi.example.org\n[ai]\n*.example.org',
                    '[ai]\n*.example.org\n[proxy]\napi.example.org\n+.example.org'):
            active = custom.remaining(custom.parse(raw), custom.shadow_matches('', ads))
            block = custom.shadow_block(active, settings, ads)
            self.assertEqual(block.splitlines()[1:], [
                'DOMAIN-SUFFIX,ads.example.org,Reject-Drop', 'DOMAIN,example.org,REJECT',
                'DOMAIN,ad.example.org,REJECT', 'DOMAIN,api.example.org,P,force-remote-dns',
                'DOMAIN-WILDCARD,*.example.org,A', 'DOMAIN-SUFFIX,example.org,P,force-remote-dns', ''])
            self.assertEqual(custom.remaining(active, ['domain:example.org']), {})
            self.assertEqual(custom.remaining(active, ['full:example.org']), active)

    def test_existing_business_and_ads_keep_precedence(self):
        requested = custom.parse('api.openai.com\nsub.ads.example\n[ai]\ntest.example')
        matches = custom.shadow_matches('DOMAIN-SUFFIX,openai.com,A',
                                        'DOMAIN-SUFFIX,ads.example,Reject-Drop\nDOMAIN,test.example,DIRECT')
        self.assertEqual(custom.remaining(requested, matches), {'test.example':'ai'})
        self.assertEqual(custom.remaining(requested, ['keyword:ads', 'full:api.openai.com']),
                         {'test.example':'ai'})

    def test_four_subscriptions_rebind_and_reject_tampering(self):
        f = fixtures.ReleaseEndToEndTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        path = f.work / custom.FILE
        path.write_text('new.example\nad1.example\napi.openai.com\n+.site.example\n[ai]\nproxy1.example\nad2.example\n*.sub.site.example\n',
                        encoding='utf-8-sig')
        for i in ('First', 'Renamed'):
            f.write_json(f.work / 'config/user-settings.json',
                         dict(openai_node_name='Mobile AI '+i, johnshall_proxy_node_name='Mobile Main '+i,
                              v2rayn_ai_node_name='PC AI '+i, v2rayn_proxy_node_name='PC Main '+i))
            f.command('git','add','config')
            f.command('git','commit','-m',i)
            f.command('git','push','origin','HEAD:main')
            status_file = f.build_pair(i)
            state = f.read_json(status_file)
            conflicts = f.read_json(Path(state['reports']['v2rayn']))['routing_conflicts']['pairs']
            self.assertIn({'field': 'domain', 'proxy_rule': 'full:ad2.example',
                           'earlier_block_rule': 'full:ad2.example'}, conflicts)
            for key in release.FIXED_VARIANTS:
                report = status_file.parent / (key + '.json')
                flags = ['--domain-only'] if key == 'v2rayn_domain' else []
                f.command(sys.executable,'-B','scripts/build_v2rayn_dual.py',
                          '--source-report',state['reports']['v2rayn'],'--report-file',str(report),*flags)
                state['reports'][key] = str(report)
                state[key] = dict(exit_code=0, error='')
            f.write_json(status_file,state)
            published = f.publish(status_file)
            self.assertTrue(published['publish']['success'])
            for key, files in release.RELEASE_FILES.items():
                self.assertEqual(published[key]['exit_code'],0)
                raw = f.remote_text(files[0])
                if key == 'shadowrocket_ai':
                    self.assertIn(f'DOMAIN,new.example,Mobile Main {i},force-remote-dns',raw)
                    self.assertIn(f'DOMAIN,proxy1.example,Mobile AI {i},force-remote-dns',raw)
                    self.assertIn(f'DOMAIN-WILDCARD,*.sub.site.example,Mobile AI {i}\n',raw)
                    self.assertIn(f'DOMAIN-SUFFIX,site.example,Mobile Main {i},force-remote-dns',raw)
                    self.assertNotIn('DOMAIN,ad1.example,Mobile',raw)
                    self.assertNotIn('DOMAIN,api.openai.com,Mobile Main',raw)
                    continue
                rows = json.loads(raw)
                layers = [(r['domain'],r['outboundTag']) for r in rows if 'domain' in r]
                main, ai = ('proxy','proxy') if key == 'v2rayn' else ('PC Main '+i,'PC AI '+i)
                for host, tag in [('new.example',main),('proxy1.example',ai),
                                  ('site.example',main),('sub.site.example',main),
                                  ('a.b.sub.site.example',ai),('badsite.example','direct'),
                                  ('sub.new.example','direct'),('ad1.example','block'),('ad2.example','block'),('api.openai.com',ai)]:
                    self.assertEqual(routes.first_domain(layers,host),tag)
            self.assertIn('自定义域名', f.notify(status_file))
            self.assertIn('自定义域名', (f.tmp/'summary.md').read_text())
        for key in ('shadowrocket_ai','v2rayn'):
            artifact, baseline = release.RELEASE_FILES[key][:2]
            report = f.read_json(Path(state['reports'][key]))
            target = f.work / artifact
            original = target.read_text()
            target.write_text(original.replace('new.example','tampered.example'))
            with self.assertRaisesRegex(ValueError,'custom domain bindings'):
                routes.verify_release_routes(key,f.work,f.read_json(f.work / baseline),report)
            target.write_text(original)
        path.write_text('changed.example')
        with self.assertRaisesRegex(ValueError,'current build inputs'):
            release.validate_release('v2rayn',state,f.work)


class MuseSyncTests(unittest.TestCase):
    def test_only_configured_muse_is_accepted(self):
        hosts = custom.parse('[ai]\n+.muse.ai\n[proxy]\nsite.example')
        def fetch(url, **kwargs):
            prefix = '+.' if url.endswith('.list') else ''
            return ''.join(prefix + h + '\n' for h in (
                'muse.ai', 'meta.ai', 'facebook.com', 'instagram.com', 'vibes.ai')).encode()
        synced, records = custom.sync_muse(hosts, fetch, None, 'test')
        self.assertEqual(synced, hosts)
        self.assertEqual(set(records), set(custom.MUSE_SOURCES))
        for record in records.values():
            self.assertEqual(record['rules'], ['+.muse.ai'])
        self.assertEqual(custom.sync_muse({}, self.fail, None, 'test'), ({}, {}))

    def test_outage_and_lookalikes_preserve_last_good(self):
        def fetch(url, **kwargs):
            if url.endswith('.list'):
                raise TimeoutError()
            return b'notmuse.ai\nmuse.ai.example\n# muse.ai\n'
        hosts = {'+.muse.ai': 'ai'}
        old = {'muse_v2fly': {'sha256': 'last-good'}}
        self.assertEqual(custom.sync_muse(hosts, fetch, {'sources': old}, 'test'), (hosts, old))
