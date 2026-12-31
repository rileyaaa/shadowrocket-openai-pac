"""Positive coverage, negative isolation, exact scope and review reminders."""
from datetime import date, timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import route_semantics as sem
import approved_dependency_review as dep
import build
import ai_services as ai


class RoutingQualityTests(unittest.TestCase):
    def test_same_proxy_tag_does_not_hide_non_target_interception(self):
        ordinary = [(['domain:google.com'], 'proxy')]
        with self.assertRaisesRegex(ValueError, 'mail.google.com'):
            sem.require_isolation([(['domain:google.com'], 'proxy')], ordinary, ['mail.google.com'])
        sem.require_isolation([(['domain:gemini.google.com'], 'proxy')], ordinary, ['mail.google.com'])

    def test_exact_host_and_suffix_boundary(self):
        overlay = [(['full:js.stripe.com', 'domain:openai.com'], 'AI')]
        sem.require_isolation(overlay, [], ['sub.js.stripe.com', 'notopenai.com', 'openai.com.example'])
        with self.assertRaisesRegex(ValueError, 'sub.js.stripe.com'):
            sem.require_isolation([(['domain:js.stripe.com'], 'AI')], [], ['sub.js.stripe.com'])

    def test_shadow_negative_check_and_extra_rule_not_in_reviewed_inputs(self):
        voice = ['IP-CIDR,8.8.8.8/32']
        start = '[General]\n[Rule]\nIP-CIDR,8.8.8.8/32,AI,no-resolve\n'
        domains = ''.join('DOMAIN,'+h+',AI,force-remote-dns\n' for h in sem.RELEASE_HOSTS)
        end = '# [3] Johnshall full original rules, Proxy mapped to exact configured node\nDOMAIN,mail.google.com,Ordinary\nFINAL,direct\n[URL Rewrite]\n'
        expected = {'DOMAIN,'+h for h in sem.RELEASE_HOSTS}
        settings = {'openai_node_name':'AI'}
        sem.verify_shadow(start+domains+end, settings, voice, expected_domains=expected)
        with self.assertRaisesRegex(ValueError, 'Non-target host'):
            sem.verify_shadow(start+domains+'DOMAIN-SUFFIX,google.com,AI,force-remote-dns\n'+end, settings, voice)
        with self.assertRaisesRegex(ValueError, 'differ from reviewed inputs'):
            sem.verify_shadow(start+domains+'DOMAIN,unknown.example,AI,force-remote-dns\n'+end,
                              settings, voice, expected_domains=expected)

    def test_v2_missing_dedicated_host_cannot_fall_back_to_johnshall_proxy(self):
        def row(label, field, values, action):
            return {'remarks':label+' / '+action,field:values,'outboundTag':action,'enabled':True}
        rows = [
          row('local','ip',['127.0.0.0/8','::1/128','geoip:private'],'direct'),
          row('local','domain',['full:localhost','domain:localhost.localdomain'],'direct'),
          row('Johnshall ads and tracking','domain',['full:ad.test'],'block'),
          row('BitBrowser verified process','process',['BitBrowser.exe'],'proxy'),
          row('BitBrowser selected domains','domain',['domain:bit.test'],'proxy'),
          row('OpenAI official Voice IPs','ip',['8.8.8.8/32'],'proxy'),
          row('OpenAI reviewed and user extras','domain',['full:'+x for x in sem.RELEASE_HOSTS],'proxy'),
          row('Gemini approved rules','domain',['domain:gemini.google.com'],'proxy'),
          row('Claude approved rules','domain',['domain:claude.ai'],'proxy'),
          row('Johnshall original order','domain',['domain:openai.com','domain:google.com'],'proxy'),
          {'port':'0-65535','outboundTag':'direct','enabled':True}]
        sem.verify_v2(rows,['IP-CIDR,8.8.8.8/32'],['BitBrowser.exe'])
        rows[6]['domain'].remove('full:api.openai.com')
        with self.assertRaisesRegex(ValueError, 'api.openai.com'):
            sem.verify_v2(rows,['IP-CIDR,8.8.8.8/32'],['BitBrowser.exe'])
        rows[6]['domain'].append('full:api.openai.com')
        rows[7]['domain'].append('domain:google.com')
        with self.assertRaisesRegex(ValueError, 'Non-target host'):
            sem.verify_v2(rows,['IP-CIDR,8.8.8.8/32'],['BitBrowser.exe'])

    def test_shadow_fallback_cannot_disappear_or_move_between_layers(self):
        expected = [
            ['IP-CIDR,8.8.8.8/32'], ['DOMAIN-SUFFIX,openai.com'],
            ['DOMAIN-SUFFIX,openai.com'], ['DOMAIN,gemini.google.com'],
            ['DOMAIN,claude.ai'],
        ]
        body = '\n'.join(marker + '\n' + '\n'.join(rule + ',AI' for rule in rows)
                         for marker, rows in zip(sem.SHADOW_LAYERS, expected))
        sem.verify_shadow_layers(body, expected)
        # The same OpenAI domain still exists in auto; the independent manual
        # fallback nevertheless must not vanish or change its position.
        missing = body.replace(sem.SHADOW_LAYERS[2] + '\nDOMAIN-SUFFIX,openai.com,AI',
                               sem.SHADOW_LAYERS[2])
        with self.assertRaisesRegex(ValueError, 'differs from reviewed inputs'):
            sem.verify_shadow_layers(missing, expected)
        with self.assertRaisesRegex(ValueError, 'order or boundary'):
            sem.verify_shadow_layers(body.replace(sem.SHADOW_LAYERS[2], '# lost'), expected)

    def test_malformed_v2_serialized_objects_fail_as_validation_errors(self):
        local = {'ip':['127.0.0.0/8', '::1/128', 'geoip:private'],
                 'outboundTag':'direct','enabled':True}
        localhost = {'domain':['full:localhost','domain:localhost.localdomain'],
                     'outboundTag':'direct','enabled':True}
        final = {'port':'0-65535','outboundTag':'direct','enabled':True}
        for bad in (None, 5, ['ip']):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'routing list'):
                sem.verify_v2([local, localhost, bad, final], [], [])
        with self.assertRaisesRegex(ValueError, 'layer label'):
            sem.verify_v2([local, localhost, {'remarks': None, 'enabled': True}, final], [], [])
        with self.assertRaisesRegex(ValueError, 'matching values'):
            sem.verify_v2([local, localhost, {'remarks':'Johnshall ads and tracking / block',
                'enabled':True,'outboundTag':'block','domain':[5]}, final], [], [])

    def test_v2_extra_predicate_cannot_narrow_existing_route(self):
        for field, value in (('ip', ['8.8.8.8/32']), ('process', ['BitBrowser.exe']),
                             ('domain', ['full:localhost']), ('port', '0-65535')):
            row = {'outboundTag':'proxy','enabled':True,field:value}
            sem.require_route_shape(row,field)
            other = 'network' if field == 'port' else 'port'
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'Unexpected condition'):
                sem.require_route_shape({**row,other:'443'},field)
        with self.assertRaisesRegex(ValueError, 'Invalid matching values'):
            sem.require_route_shape({'outboundTag':'proxy','enabled':True,'ip':[]},'ip')

    def test_current_known_shared_scopes_have_review_records(self):
        policy = json.loads((ROOT / dep.POLICY).read_text(encoding='utf-8'))
        # The live ledger is maintained over time; never freeze it to a historical test date.
        dep.validate_policy(policy, dep.review.today())
        tracked = {}
        for item in policy['groups']:
            tracked.setdefault(item['scope'],set()).update(item['rules'])
        self.assertTrue((build.OFFICIAL_CHATGPT_SHARED_RULES | build.OFFICIAL_CODEX_SHARED_RULES
                         | {'DOMAIN-SUFFIX,host.livekit.cloud','DOMAIN-SUFFIX,turn.livekit.cloud',
                            'DOMAIN-SUFFIX,openai.com.cdn.cloudflare.net'}) <= tracked['openai'])
        for service in ('gemini','claude'):
            self.assertTrue({'DOMAIN,'+h for h in ai.APPROVED_HOSTS[service]} <= tracked[service])
        # Future manually approved exact hosts outside an already reviewed
        # product namespace must be registered in the advisory ledger too.
        for service, rules in ai.load_manual(ai.MANUAL.read_text(encoding='utf-8')).items():
            for rule in rules:
                kind, host = rule.split(',', 1)
                if kind == 'DOMAIN' and not any(
                        host == suffix or host.endswith('.' + suffix)
                        for suffix in ai.APPROVED_SUFFIXES[service]):
                    self.assertIn(rule, tracked[service])
        from v2rayn_core import load_bitbrowser_domains
        for host, confidence, _ in load_bitbrowser_domains(
                (ROOT / 'data/bitbrowser_domains.txt').read_text(encoding='utf-8')):
            if confidence == 'user':
                self.assertIn(host, tracked['bitbrowser'])
        # All extra user-specified rules NOT covered by the common OpenAI
        # allowlist must be tracked separately. Intentional duplicate regex
        # for the already reviewed Azure host is not a separate vendor scope.
        from build_v2rayn import parse_user_extra
        for field, value, action in parse_user_extra((ROOT/'config/v2rayn/openai-extra.rules').read_text(encoding='utf-8')):
            if value.startswith('regexp:'):
                # The existing one-label Azure WebPubSub pattern has a
                # separately documented common rule; any new regex needs
                # its own tracked review, not a silent exemption.
                if value != 'regexp:^chatgpt-async-webps-prod-[^.]+[.]webpubsub[.]azure[.]com$':
                    self.assertIn(value, tracked['v2rayn_openai'])
                continue
            kind,host = value.split(':',1)
            rule = ('DOMAIN,' if kind=='full' else 'DOMAIN-SUFFIX,')+host
            if not (build.is_openai_specific_rule(rule) or rule in build.OFFICIAL_CHATGPT_SHARED_RULES
                    or rule in build.OFFICIAL_CODEX_SHARED_RULES):
                self.assertIn(value,tracked['v2rayn_openai'])

    def test_product_and_browser_reviews_include_current_permissions(self):
        ledger = json.loads((ROOT / dep.POLICY).read_text(encoding='utf-8'))
        tracked = {}
        for group in ledger['groups']:
            tracked.setdefault(group['scope'], set()).update(group['rules'])
        for service in ('gemini', 'claude'):
            self.assertTrue({'DOMAIN-SUFFIX,' + h for h in ai.APPROVED_SUFFIXES[service]}
                            <= tracked[service])
            self.assertTrue(set(ai.load_manual(ai.MANUAL.read_text())[service]) <= tracked[service])
        self.assertTrue(set(build.parse_manual(ROOT / 'config/manual-openai.rules')) <= tracked['openai'])
        from v2rayn_core import load_bitbrowser_domains, load_processes
        for host, confidence, _ in load_bitbrowser_domains((ROOT / 'data/bitbrowser_domains.txt').read_text()):
            if confidence in ('user', 'official'):
                self.assertIn(host, tracked['bitbrowser'])
        processes = load_processes((ROOT / 'config/v2rayn/verified-processes.txt').read_text())
        self.assertTrue(set(processes) <= tracked['bitbrowser'])

    def test_due_calendar_and_delivery_cycle(self):
        row = {'id':'shared-test','scope':'openai','rules':['DOMAIN,shared.example'],
               'reviewed_at':'2026-01-31','evidence':'fixture','note':'fixture'}
        policy = {'version':1,'groups':[row]}
        state = {'version':1,'sent':{}}
        due = date(2026,7,31)
        self.assertFalse(dep.evaluate(policy,state,on=due-timedelta(days=1))['alerts'])
        result = dep.evaluate(policy,state,on=due)
        self.assertEqual(result['alerts'][0]['due_on'],'2026-07-31')
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'receipts.json'
            self.assertEqual(dep.evaluate(policy,state,on=due)['alerts'],result['alerts'])
            dep.acknowledge(result,path,on=due)
            state=dep.read_state(path,due)
            self.assertEqual(dep.evaluate(policy,state,on=due+timedelta(days=29))['alerts'],[])
            self.assertEqual(len(dep.evaluate(policy,state,on=due+timedelta(days=30))['alerts']),1)
            row['reviewed_at']='2026-08-01'
            self.assertFalse(dep.evaluate(policy,state,on=date(2026,8,1))['alerts'])
            row['reviewed_at']=None
            self.assertEqual(dep.evaluate(policy,state,on=date(2026,8,1))['alerts'][0]['status'],'initial_review')


if __name__ == '__main__':
    unittest.main()
