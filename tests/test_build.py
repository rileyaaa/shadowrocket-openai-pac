import json
from pathlib import Path
import sys
import tempfile
import unittest
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build


class BuildTest(unittest.TestCase):
    def test_shadow_final_validation(self):
        build.validate_shadow_final([
            'DOMAIN,ordinary.example,Exact Node',
            ' final , DIRECT ',
            '# FINAL,direct is the fallback',
            '; FINAL,Proxy is not active',
        ])
        for rows in (
            ['FINAL,direct', 'final , direct'],
            ['FINAL,Proxy'],
            ['FINAL,direct,no-resolve'],
            ['FINAL,direct', 'DOMAIN,example.com,DIRECT'],
            ['# FINAL,direct'],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                build.validate_shadow_final(rows)

    def test_only_johnshall_policy_field_is_replaced(self):
        node = 'Ordinary node'
        cases = (
            ('DOMAIN-KEYWORD,proxy,DIRECT', 'DOMAIN-KEYWORD,proxy,DIRECT', 'DIRECT'),
            ('DOMAIN-KEYWORD,reject,Proxy', 'DOMAIN-KEYWORD,reject,Ordinary node', 'PROXY'),
            ('DOMAIN,example.com, Proxy ', 'DOMAIN,example.com, Ordinary node ', 'PROXY'),
            ('IP-CIDR,8.8.8.0/24,proxy,no-resolve', 'IP-CIDR,8.8.8.0/24,Ordinary node,no-resolve', 'PROXY'),
            ('; DOMAIN,example.com,Proxy', '; DOMAIN,example.com,Proxy', None),
            ('# DOMAIN,example.com,Proxy', '# DOMAIN,example.com,Proxy', None),
            ('FINAL,direct', 'FINAL,direct', None),
            ('DOMAIN,ads.example,REJECT-DROP', 'DOMAIN,ads.example,REJECT-DROP', 'REJECT-DROP'),
        )
        for original, expected, policy in cases:
            with self.subTest(original=original):
                self.assertEqual(build.johnshall_policy(original), policy)
                self.assertEqual(build.map_johnshall_proxy(original, node), expected)

    def test_openai_review_wildcard_coverage_is_not_compaction(self):
        pattern = 'DOMAIN-WILDCARD,chatgpt-async-webps-prod-*.webpubsub.azure.com'
        host = 'DOMAIN,chatgpt-async-webps-prod-example.webpubsub.azure.com'
        self.assertTrue(build.approved_openai_covers(pattern, host))
        self.assertFalse(build.domain_rule_covers(pattern, host))
        for rule in (
            'DOMAIN,chatgpt-async-webps-prod-x.y.webpubsub.azure.com',
            'DOMAIN,chatgpt-async-webps-prod-.webpubsub.azure.com',
            'DOMAIN,chatgpt-async-webps-prod-x.webpubsub.azure.com.bad.test',
            'DOMAIN-SUFFIX,webpubsub.azure.com',
            'DOMAIN-SUFFIX,chatgpt-async-webps-prod-example.webpubsub.azure.com',
            'regexp:.*webpubsub.*',
        ):
            with self.subTest(rule=rule):
                self.assertFalse(build.approved_openai_covers(pattern, rule))

    def test_embedded_ruleset_format_does_not_change_reviewed_scope(self):
        url = build.RULESET_SOURCES['apple_news'][0]
        rules = build.parse_embedded_ruleset(
            '\ufeff# TOTAL: 2\r\n domain , a.example \r\nDomain-Suffix,b.example\r\n')
        self.assertEqual(rules, ['DOMAIN,a.example', 'DOMAIN-SUFFIX,b.example'])
        expected = build.inline_ruleset(f'RULE-SET,{url},Proxy', {url: rules})
        self.assertEqual(build.inline_ruleset(f' rule-set , {url} , Proxy ', {url: rules}), expected)
        for raw in ('# TOTAL: 2\nDOMAIN,a.example\n',
                    '# TOTAL: 2\nDOMAIN,a.example\n domain , A.EXAMPLE \n',
                    '# TOTAL: 1\nDOMAIN,a.example,DIRECT\n',
                    '# TOTAL: 1\nrule-set,https://other.example/list\n'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                build.parse_embedded_ruleset(raw)
        for line in (f'DOMAIN-SET,{url},Proxy',
                     'RULE-SET,https://other.example/list,Proxy',
                     f'RULE-SET,{url},Proxy,no-resolve'):
            with self.subTest(line=line), self.assertRaises(ValueError):
                build.inline_ruleset(line, {url: rules})

    def test_openai_rejection_blocks_full_scope_but_not_approved_child(self):
        import review_queue
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            policy = review_queue.default_policy()
            path = root / 'config/review-decisions.json'
            def reject(rule):
                policy['rejected_rules'] = [{'rule': rule, 'reason': 'fixture',
                    'reviewed_at': review_queue.today().isoformat()}]
                review_queue.write_json(path, policy)
            reject('DOMAIN-SUFFIX,sentry.io')
            build.check_openai_rejections(['DOMAIN,o33249.ingest.sentry.io'], root)
            with self.assertRaisesRegex(ValueError, 'approved/rejected rule conflict'):
                build.check_openai_rejections(['DOMAIN-SUFFIX,sentry.io'], root)
            reject('DOMAIN,api.openai.com')
            with self.assertRaisesRegex(ValueError, 'approved/rejected rule conflict'):
                build.check_openai_rejections(['DOMAIN-SUFFIX,openai.com'], root)
            build.check_openai_rejections(['DOMAIN,auth.openai.com'], root)
            reject('DOMAIN,chatgpt-async-webps-prod-example.webpubsub.azure.com')
            with self.assertRaisesRegex(ValueError, 'approved/rejected rule conflict'):
                build.check_openai_rejections(
                    ['DOMAIN-WILDCARD,chatgpt-async-webps-prod-*.webpubsub.azure.com'], root)
            reject('include:unknown-source')
            build.check_openai_rejections(['DOMAIN-SUFFIX,openai.com'], root)

    def test_domains(self):
        data = "+.chatgpt.com\nopenai.com\n" + "\n".join(
            f"host{i}.example.org" for i in range(9)
        )
        self.assertIn("DOMAIN-SUFFIX,chatgpt.com",
                      build.parse_domain_list(data, "meta"))
        typed = "IP-ASN,20473\nDOMAIN-KEYWORD,openai\n" + "\n".join(
            f"DOMAIN-SUFFIX,site{i}.example.org" for i in range(9)
        )
        self.assertFalse(any("IP-ASN" in rule for rule in
                             build.parse_domain_list(typed, "typed")))

    def test_automatic_openai_filter_does_not_override_other_websites(self):
        raw = [
            "DOMAIN-SUFFIX,openai.com",
            "DOMAIN-SUFFIX,chatgpt.com",
            "DOMAIN-SUFFIX,oaistatic.com",
            "DOMAIN-SUFFIX,oaiusercontent.com",
            "DOMAIN-SUFFIX,oaistatsig.com",
            "DOMAIN-SUFFIX,sora.com",
            "DOMAIN-SUFFIX,chat.com",
            "DOMAIN-SUFFIX,crixet.com",
            "DOMAIN-SUFFIX,chatgpt.site",
            "DOMAIN-SUFFIX,chatgpt.livekit.cloud",
            "DOMAIN,openaiassets.blob.core.windows.net",
            "DOMAIN,openaiapi-site.azureedge.net",
            "DOMAIN-SUFFIX,auth0.com",
            "DOMAIN-SUFFIX,stripe.com",
            "DOMAIN-SUFFIX,intercom.io",
            "DOMAIN-SUFFIX,sentry.io",
            "DOMAIN-SUFFIX,statsig.com",
            "DOMAIN-SUFFIX,host.livekit.cloud",
            "DOMAIN-SUFFIX,turn.livekit.cloud",
            "DOMAIN-KEYWORD,openai",
            "DOMAIN,static.cloudflareinsights.com",
            "DOMAIN-SUFFIX,algolia.net",
        ]
        result = build.filter_auto_domains(raw)
        self.assertIn("DOMAIN-SUFFIX,chatgpt.com", result)
        self.assertIn("DOMAIN,openaiassets.blob.core.windows.net", result)
        self.assertIn("DOMAIN-SUFFIX,host.livekit.cloud", result)
        self.assertIn("DOMAIN-SUFFIX,turn.livekit.cloud", result)
        for shared in (
            "DOMAIN-SUFFIX,auth0.com", "DOMAIN-SUFFIX,stripe.com",
            "DOMAIN-SUFFIX,intercom.io", "DOMAIN-SUFFIX,sentry.io",
            "DOMAIN-SUFFIX,statsig.com",
            "DOMAIN-KEYWORD,openai", "DOMAIN,static.cloudflareinsights.com",
            "DOMAIN-SUFFIX,algolia.net",
        ):
            with self.subTest(shared=shared):
                self.assertNotIn(shared, result)

    def test_shared_livekit_turn_is_narrow_explicit_exception(self):
        # The two vendor TURN subdomains were deliberately opted in; never
        # broaden to *.livekit.cloud or all UDP/3478 for unrelated apps.
        approved = (
            "DOMAIN-SUFFIX,host.livekit.cloud",
            "DOMAIN-SUFFIX,turn.livekit.cloud",
        )
        active = build.parse_manual(build.ROOT / "config/manual-openai.rules")
        for rule in approved:
            with self.subTest(rule=rule):
                self.assertTrue(build.is_openai_specific_rule(rule))
                self.assertIn(rule, active)
                self.assertIn(rule, build.filter_auto_domains(
                    ["DOMAIN-SUFFIX,openai.com", "DOMAIN-SUFFIX,chatgpt.com",
                     "DOMAIN-SUFFIX,oaistatic.com", "DOMAIN-SUFFIX,oaiusercontent.com",
                     "DOMAIN-SUFFIX,oaistatsig.com", "DOMAIN-SUFFIX,sora.com",
                     "DOMAIN-SUFFIX,chat.com", "DOMAIN-SUFFIX,crixet.com",
                     "DOMAIN-SUFFIX,chatgpt.site", "DOMAIN-SUFFIX,chatgpt.livekit.cloud",
                     rule]
                ))
        for too_broad in (
            "DOMAIN-SUFFIX,livekit.cloud",
            "DOMAIN-SUFFIX,production.livekit.cloud",
            "DOMAIN-SUFFIX,rtc.livekit.cloud",
            "DOMAIN-SUFFIX,workos.com",
            "DOMAIN-SUFFIX,cloudflare.com",
        ):
            with self.subTest(too_broad=too_broad):
                self.assertFalse(build.is_openai_specific_rule(too_broad))
                self.assertNotIn(too_broad, active)
        self.assertNotIn("AND,((PROTOCOL,UDP),(DST-PORT,3478))", active)

    def test_verified_openai_showcase_domains_are_precise(self):
        manual = build.parse_manual(build.ROOT / "config/manual-openai.rules")
        for rule in (
            "DOMAIN-SUFFIX,openai.fm",
            "DOMAIN,chatkit.world",
            "DOMAIN,openai-photobooth-demo.vercel.app",
            "DOMAIN,openai-realtime-solar-system-demo.vercel.app",
        ):
            with self.subTest(rule=rule):
                self.assertIn(rule, manual)
                self.assertTrue(build.is_openai_specific_rule(rule))
        self.assertTrue(build.domain_rule_covers(
            "DOMAIN-SUFFIX,openai.fm", "DOMAIN,www.openai.fm"
        ))
        for unrelated in (
            "DOMAIN-SUFFIX,vercel.app",
            "DOMAIN,unrelated-project.vercel.app",
            "DOMAIN-SUFFIX,chatkit.world",
        ):
            with self.subTest(unrelated=unrelated):
                self.assertFalse(build.is_openai_specific_rule(unrelated))

    def test_current_official_openai_first_party_hosts(self):
        # First-party / dedicated hostnames from OpenAI's network guidance
        # and Codex cloud agent documentation as checked 2026-10-12.
        auto = build.filter_auto_domains([
            f"DOMAIN-SUFFIX,{root}" for root in
            ("openai.com", "chatgpt.com", "chatgpt.site", "oaistatic.com",
             "oaiusercontent.com", "oaistatsig.com", "sora.com", "chat.com",
             "crixet.com", "chatgpt.livekit.cloud")
        ] + ["DOMAIN,openaiassets.blob.core.windows.net",
             "DOMAIN,openaiapi-site.azureedge.net"])
        rules = auto + build.parse_manual(build.ROOT / "config/manual-openai.rules")

        def covers(host):
            return any(
                (kind == "DOMAIN" and host == suffix) or
                (kind == "DOMAIN-SUFFIX" and
                 (host == suffix or host.endswith("." + suffix)))
                for kind, suffix in (item.split(",", 1) for item in rules)
                if kind in {"DOMAIN", "DOMAIN-SUFFIX"}
            )

        for host in (
            "api.openai.com", "auth.openai.com", "platform.openai.com",
            "setup.auth.openai.com", "ios.chat.openai.com",
            "ws.chatgpt.com", "codex-cloud-environments.chatgpt.com",
            "files.oaiusercontent.com", "cdn.oaistatic.com",
            "events.oaistatsig.com", "cdn.openaimerge.com",
            "openaiassets.blob.core.windows.net",
        ):
            with self.subTest(host=host):
                self.assertTrue(covers(host), host)

    def test_official_chatgpt_network_allowlist_routes_to_dedicated_node(self):
        # OpenAI official ChatGPT network guidance, checked 2026-10-12.
        manual = build.parse_manual(build.ROOT / "config/manual-openai.rules")
        rules = ["DOMAIN-SUFFIX,openai.com", "DOMAIN-SUFFIX,chatgpt.com"] + manual
        def covers(host):
            return any(
                (kind == "DOMAIN" and host == name) or
                (kind == "DOMAIN-SUFFIX" and (host == name or host.endswith("." + name)))
                for kind, name in (rule.split(",", 1) for rule in rules)
                if kind in {"DOMAIN", "DOMAIN-SUFFIX"}
            )
        destinations = (
            "sub.auth.openai.com",
            "chatgpt.com",
            "sub.ct.sendgrid.net",
            "sub.intercom.io",
            "sub.intercomcdn.com",
            "sub.oaistatic.com",
            "sub.oaiusercontent.com",
            "sub.openai.com",
            "sub.oaistatsig.com",
            "android.chat.openai.com",
            "auth0.openai.com",
            "cdn.openaimerge.com",
            "cdn.workos.com",
            "challenges.cloudflare.com",
            "chat.openai.com",
            "desktop.chat.openai.com",
            "forwarder.workos.com",
            "frontend-apps-multi-region.workos.com",
            "humb.apple.com",
            "images.workoscdn.com",
            "ios.chat.openai.com",
            "js.intercomcdn.com",
            "js.stripe.com",
            "o207216.ingest.sentry.io",
            "o33249.ingest.sentry.io",
            "rum.browser-intake-datadoghq.com",
            "setup.auth.openai.com",
            "setup.workos.com",
            "tcr9i.chat.openai.com",
            "workos.imgix.net",
            "ws.chatgpt.com",
        )
        for host in destinations:
            with self.subTest(host=host):
                self.assertTrue(covers(host), host)
        for rule in build.OFFICIAL_CHATGPT_SHARED_RULES:
            with self.subTest(rule=rule):
                self.assertIn(rule, manual)
                self.assertFalse(build.is_openai_specific_rule(rule))
        for unsafe in ("DOMAIN-SUFFIX,workos.com", "DOMAIN-SUFFIX,stripe.com",
                       "DOMAIN-SUFFIX,cloudflare.com",
                       "DOMAIN-SUFFIX,arkoselabs.com"):
            with self.subTest(unsafe=unsafe):
                self.assertNotIn(unsafe, manual)
                self.assertNotIn(unsafe, build.OFFICIAL_CHATGPT_SHARED_RULES)

    def test_official_codex_feedback_sentry_is_exact_host_only(self):
        # OpenAI's Codex source specifies this Sentry feedback endpoint,
        # but other tenants and the entire sentry.io domain are unverified.
        approved = "DOMAIN,o33249.ingest.us.sentry.io"
        manual = build.parse_manual(build.ROOT / "config/manual-openai.rules")
        self.assertIn(approved, manual)
        self.assertIn(approved, build.OFFICIAL_CODEX_SHARED_RULES)
        self.assertFalse(build.is_openai_specific_rule(approved))
        self.assertTrue(build.domain_rule_covers(approved, approved))
        for unrelated in (
            "DOMAIN,another.ingest.us.sentry.io",
            "DOMAIN,sub.o33249.ingest.us.sentry.io",
            "DOMAIN-SUFFIX,ingest.us.sentry.io",
            "DOMAIN-SUFFIX,sentry.io",
        ):
            with self.subTest(unrelated=unrelated):
                self.assertFalse(build.domain_rule_covers(approved, unrelated))
                self.assertNotIn(unrelated, manual)
                self.assertNotIn(unrelated, build.OFFICIAL_CODEX_SHARED_RULES)

    def test_review_20261205_openai_candidates(self):
        search = "DOMAIN-SUFFIX,searchgpt.com"
        regional = "DOMAIN,o207216.ingest.us.sentry.io"
        cdn = "DOMAIN,cdn.openaimerge.com"
        merge = "DOMAIN-SUFFIX,openaimerge.com"
        manual = build.parse_manual(build.ROOT / "config/manual-openai.rules")
        self.assertTrue(build.is_openai_specific_rule(search))
        self.assertIn(search, manual)
        self.assertIn(search, build.filter_auto_domains([search, regional, merge]))
        self.assertIn(regional, build.REVIEWED_OPENAI_REGIONAL_RULES)
        self.assertIn(regional, manual)
        self.assertFalse(build.is_openai_specific_rule(regional))
        self.assertNotIn(regional, build.filter_auto_domains([regional]))
        self.assertIn(cdn, manual)
        for forbidden in (merge, "DOMAIN-SUFFIX,sentry.io",
                          "DOMAIN-SUFFIX,ingest.us.sentry.io",
                          "DOMAIN-SUFFIX,o207216.ingest.us.sentry.io",
                          "DOMAIN,o999999.ingest.us.sentry.io"):
            with self.subTest(forbidden=forbidden):
                self.assertFalse(build.is_openai_specific_rule(forbidden))
                self.assertNotIn(forbidden, manual)
                self.assertNotIn(forbidden, build.REVIEWED_OPENAI_REGIONAL_RULES)
                self.assertFalse(build.domain_rule_covers(regional, forbidden))
        self.assertFalse(build.domain_rule_covers(cdn, merge))
        build.check_openai_rejections([search, regional, cdn], build.ROOT)

    def test_voice(self):
        doc = json.dumps({"prefixes": [
            {"ipv4Prefix": f"1.1.1.{i}/32"} for i in range(1, 6)
        ]})
        self.assertEqual(len(build.parse_voice(doc.encode())), 5)
        with self.assertRaises(ValueError):
            build.parse_voice(b'{"prefixes":[{"ipv4Prefix":"0.0.0.0/0"}]}')

    def test_voice_rejects_multicast_and_site_local_even_when_globally_classified(self):
        valid = [{"ipv4Prefix": f"8.8.4.{i}/32"} for i in range(1, 6)]
        for key, value in (("ipv4Prefix", "224.0.0.1/32"),
                           ("ipv4Prefix", "239.1.2.3/32"),
                           ("ipv6Prefix", "ff02::1/128"),
                           ("ipv6Prefix", "fec0::1/128")):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Unsafe voice network"):
                build.parse_voice(json.dumps({"prefixes": valid + [{key: value}]}).encode())
        self.assertEqual(len(build.parse_voice(json.dumps({"prefixes": valid}).encode())), 5)

    def test_voice_dual_ipv4_and_ipv6(self):
        items = [{"ipv4Prefix": f"1.1.1.{i}/32"} for i in range(1, 5)]
        items.append({
            "ipv4Prefix": "8.8.8.8/32",
            "ipv6Prefix": "2001:4860:4860::8888/128",
        })
        data = json.dumps({"prefixes": items}).encode()
        result = build.parse_voice(data)
        self.assertIn("IP-CIDR,8.8.8.8/32", result)
        self.assertIn("IP-CIDR6,2001:4860:4860::8888/128", result)
        self.assertEqual(len(result), 6)

    def test_manual_full(self):
        rules = build.parse_manual(build.ROOT / "config/manual-openai.rules")
        self.assertGreater(len(rules), 20)
        self.assertIn("DOMAIN-SUFFIX,openai.com", rules)
        self.assertIn("DOMAIN-SUFFIX,chatgpt.com", rules)
        self.assertIn("DOMAIN,cdn.openaimerge.com", rules)
        self.assertNotIn("DOMAIN-SUFFIX,prodregistryv2.org", rules)
        self.assertNotIn("DOMAIN-SUFFIX,statsig.com", rules)
        self.assertNotIn("AND,((PROTOCOL,UDP),(DST-PORT,3478))", rules)

    def test_independent_layers_with_internal_dedup_only(self):
        auto = [
            "DOMAIN-SUFFIX,openai.com",
            "DOMAIN,api.openai.com",
            "DOMAIN,openaiapi-site.azureedge.net",
            "DOMAIN-SUFFIX,openaiapi-site.azureedge.net",
            "DOMAIN-SUFFIX,chatgpt.com",
            "DOMAIN,ws.chatgpt.com",
            "DOMAIN-SUFFIX,oaistatic.com",
            "DOMAIN-SUFFIX,oaiusercontent.com",
            "DOMAIN-SUFFIX,oaistatsig.com",
            "DOMAIN-SUFFIX,sora.com",
            "DOMAIN-SUFFIX,chat.com",
            "DOMAIN-SUFFIX,crixet.com",
            "DOMAIN-SUFFIX,chatgpt.site",
        ]
        manual = [
            "DOMAIN-SUFFIX,openai.com",
            "DOMAIN,login.openai.com",  # covered within manual by the parent
            "DOMAIN,openaiapi-site.azureedge.net",
            "DOMAIN,cdn.openaimerge.com",
            "DOMAIN-WILDCARD,chatgpt-async-webps-prod-*.webpubsub.azure.com",
        ]
        compact_auto, compact_manual = build.compact_openai_rules(auto, manual)
        self.assertIn("DOMAIN-SUFFIX,openai.com", compact_auto)
        self.assertIn("DOMAIN-SUFFIX,openai.com", compact_manual)
        self.assertIn("DOMAIN-SUFFIX,openaiapi-site.azureedge.net", compact_auto)
        self.assertIn("DOMAIN,openaiapi-site.azureedge.net", compact_manual)
        self.assertNotIn("DOMAIN,api.openai.com", compact_auto)
        self.assertNotIn("DOMAIN,login.openai.com", compact_manual)
        self.assertNotIn("DOMAIN,openaiapi-site.azureedge.net", compact_auto)
        self.assertEqual(compact_manual, [
            "DOMAIN-SUFFIX,openai.com",
            "DOMAIN,openaiapi-site.azureedge.net",
            "DOMAIN,cdn.openaimerge.com",
            "DOMAIN-WILDCARD,chatgpt-async-webps-prod-*.webpubsub.azure.com",
        ])
        # The manual layer is independent of upstream's additions/deletions.
        upstream_without_openai = [r for r in auto
                                   if r != "DOMAIN-SUFFIX,openai.com"]
        _, manual_after_change = build.compact_openai_rules(
            upstream_without_openai, manual
        )
        self.assertEqual(manual_after_change, compact_manual)
        # Boundary-safe suffix semantics: a.com never matches nota.com.
        self.assertFalse(build.domain_rule_covers(
            "DOMAIN,openai.com", "DOMAIN,login.openai.com"
        ))
        self.assertFalse(build.domain_rule_covers(
            "DOMAIN-SUFFIX,openai.com", "DOMAIN,notopenai.com"
        ))

    def test_manual_exact_third_party_hosts_no_generic_suffix(self):
        active = build.parse_manual(build.ROOT / "config/manual-openai.rules")
        self.assertIn("DOMAIN,openai.qualtrics.com", active)
        self.assertIn("DOMAIN,openai-api.arkoselabs.com", active)
        self.assertIn("DOMAIN,cdn.openaimerge.com", active)
        self.assertIn("DOMAIN-WILDCARD,chatgpt-async-webps-prod-*.webpubsub.azure.com", active)
        for forbidden in ("DOMAIN-SUFFIX,workos.com",
                          "DOMAIN-SUFFIX,stripe.com",
                          "DOMAIN-SUFFIX,statsig.com",
                          "DOMAIN-SUFFIX,cloudflare.com",
                          "AND,((PROTOCOL,UDP),(DST-PORT,3478))"):
            self.assertNotIn(forbidden, active)

    def test_shared_vendor_hosts_require_exact_verified_approval(self):
        for unsafe in (
            "DOMAIN-SUFFIX,openaiapi-site.azureedge.net",
            "DOMAIN-SUFFIX,openaicom.imgix.net",
            "DOMAIN-SUFFIX,azureedge.net",
            "DOMAIN-SUFFIX,workos.com",
            "DOMAIN-SUFFIX,stripe.com",
            "DOMAIN,cdn.workos.com",
            "DOMAIN,challenges.cloudflare.com",
            "DOMAIN-WILDCARD,*.workos.com",
            "DOMAIN-KEYWORD,openai",
        ):
            with self.subTest(unsafe=unsafe):
                self.assertFalse(build.is_openai_specific_rule(unsafe))
        for safe in (
            "DOMAIN,openaiapi-site.azureedge.net",
            "DOMAIN,openaicom.imgix.net",
            "DOMAIN,openai.qualtrics.com",
            "DOMAIN,openai-api.arkoselabs.com",
            "DOMAIN-SUFFIX,chatgpt.livekit.cloud",
            "DOMAIN-SUFFIX,openai.com",
        ):
            with self.subTest(safe=safe):
                self.assertTrue(build.is_openai_specific_rule(safe))

        # Officially documented shared dependencies are intentionally active.
        # Unlisted vendor hosts and overly broad suffixes must still fail.
        existing = (build.ROOT / "config/manual-openai.rules").read_text(
            encoding="utf-8"
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "manual.rules"
            for bad in (
                "DOMAIN-SUFFIX,workos.com",
                "DOMAIN,other.workos.com",
                "DOMAIN-SUFFIX,openaiapi-site.azureedge.net",
            ):
                path.write_text(existing + "\n" + bad + "\n", encoding="utf-8")
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    build.parse_manual(path)

    def test_v2fly_geosite_parser(self):
        source = "\n".join((
            "chat.com", "chatgpt.com", "chatgpt.site", "crixet.com",
            "oaistatic.com", "oaistatsig.com", "oaiusercontent.com",
            "openai.com", "sora.com",
            "full:openaiassets.blob.core.windows.net",
            r"regexp:^chatgpt-async-webps-prod-\S+-\d+\.webpubsub\.azure\.com$",
            "full:openai.qualtrics.com @ads # official annotation",
            "full:browser-intake-datadoghq.com @ads",
            "full:chat.openai.com\t# inline comment",
        ))
        parsed = build.parse_domain_list(source, "v2fly")
        self.assertIn("DOMAIN-SUFFIX,chatgpt.com", parsed)
        self.assertIn("DOMAIN,openaiassets.blob.core.windows.net", parsed)
        self.assertIn("DOMAIN,openai.qualtrics.com", parsed)
        self.assertIn("DOMAIN,chat.openai.com", parsed)
        self.assertIn(
            "DOMAIN-WILDCARD,chatgpt-async-webps-prod-*.webpubsub.azure.com",
            parsed,
        )
        self.assertNotIn("DOMAIN,openaiassets.blob.core.windows.net @ads", parsed)
        filtered = build.filter_auto_domains(parsed)
        self.assertNotIn("DOMAIN,browser-intake-datadoghq.com", filtered)
        self.assertIn("DOMAIN,openai.qualtrics.com", filtered)

    def test_manual_coverage_invariant_and_two_sources(self):
        original = build.parse_manual(build.ROOT / "config/manual-openai.rules")
        compacted = build.compact_rules_within_layer(original)
        # A manual-only rule may disappear ONLY when an emitted manual rule
        # provably covers exactly the same or more hostnames.
        for rule in original:
            with self.subTest(rule=rule):
                self.assertTrue(any(
                    build.domain_rule_covers(kept, rule) for kept in compacted
                ))
        # The two routing inputs are a generated automatic source and
        # the editable manual original; no third list is required.
        code = (build.ROOT / "scripts/build.py").read_text(encoding="utf-8")
        self.assertIn('ROOT / "rules/openai-auto.list"', code)
        self.assertNotIn('ROOT / "rules/openai-auto-domains.list"', code)
        self.assertNotIn('ROOT / "rules/openai-voice-ips.list"', code)
        self.assertNotIn('ROOT / "rules/openai-manual-fallback.list"', code)
        self.assertIn('ROOT / "config/manual-openai.rules"', code)

    def test_every_original_hy_rule_preserved_as_active_or_archived(self):
        # Independent original user HY ACL inventory (excluding geosite:openai).
        # Never drop entries merely because another list overlaps them.
        expected = {
            "DOMAIN-SUFFIX,openai.com",
            "DOMAIN-SUFFIX,oaistatic.com",
            "DOMAIN-SUFFIX,oaiusercontent.com",
            "DOMAIN-SUFFIX,oaistatsig.com",
            "DOMAIN-SUFFIX,sora.com",
            "DOMAIN-SUFFIX,chat.com",
            "DOMAIN-SUFFIX,crixet.com",
            "DOMAIN,openai.com.cdn.cloudflare.net",
            "DOMAIN,openaiapi-site.azureedge.net",
            "DOMAIN,openaiassets.blob.core.windows.net",
            "DOMAIN,openaicom-api-bdcpf8c6d2e9atf6.z01.azurefd.net",
            "DOMAIN,openaicom.imgix.net",
            "DOMAIN,openaicomproductionae4b.blob.core.windows.net",
            "DOMAIN,production-openaicom-storage.azureedge.net",
            "DOMAIN-SUFFIX,chatgpt.com",
            "DOMAIN-SUFFIX,chatgpt.site",
            "DOMAIN-WILDCARD,chatgpt-async-webps-prod-*.webpubsub.azure.com",
            "DOMAIN-SUFFIX,chatgpt.livekit.cloud",
            "DOMAIN-SUFFIX,host.livekit.cloud",
            "DOMAIN-SUFFIX,turn.livekit.cloud",
            "DOMAIN,cdn.openaimerge.com",
            "DOMAIN,cdn.workos.com",
            "DOMAIN,forwarder.workos.com",
            "DOMAIN,setup.workos.com",
            "DOMAIN,images.workoscdn.com",
            "DOMAIN,workos.imgix.net",
            "DOMAIN,challenges.cloudflare.com",
            "DOMAIN,humb.apple.com",
            "DOMAIN-SUFFIX,intercom.io",
            "DOMAIN-SUFFIX,intercomcdn.com",
            "DOMAIN-SUFFIX,ct.sendgrid.net",
            "DOMAIN,js.stripe.com",
            "DOMAIN,o207216.ingest.sentry.io",
            "DOMAIN,o33249.ingest.sentry.io",
            "DOMAIN,browser-intake-datadoghq.com",
            "DOMAIN,rum.browser-intake-datadoghq.com",
            "DOMAIN,openai.qualtrics.com",
            "AND,((PROTOCOL,UDP),(DST-PORT,3478))",
            "DOMAIN-SUFFIX,statsig.com",
            "DOMAIN-SUFFIX,statsigapi.net",
            "DOMAIN-SUFFIX,featuregates.org",
            "DOMAIN-SUFFIX,featureassets.org",
            "DOMAIN-SUFFIX,prodregistryv2.org",
        }
        self.assertEqual(len(expected), 43)
        raw = (build.ROOT / "config/manual-openai.rules").read_text(
            encoding="utf-8"
        ).splitlines()
        active = {line.strip() for line in raw
                  if line.strip().startswith(("DOMAIN", "AND,"))}
        archived = {line.strip()[2:] for line in raw
                    if line.strip().startswith(("# DOMAIN", "# AND,"))}
        self.assertFalse(expected - active - archived)
        self.assertIn("DOMAIN-SUFFIX,openai.com", active)
        self.assertIn("DOMAIN,cdn.workos.com", active)
        self.assertIn(
            "AND,((PROTOCOL,UDP),(DST-PORT,3478))", archived
        )
        # HY geosite:openai is represented by maintained public sources.
        self.assertIn('"v2fly":', (
            build.ROOT / "scripts/build.py"
        ).read_text(encoding="utf-8"))

    def test_only_two_user_variables(self):
        settings = build.load_settings()
        self.assertEqual(set(settings), build.SETTING_KEYS)
        self.assertEqual(build.SETTING_KEYS, {"openai_node_name", "johnshall_proxy_node_name"})
        for name in settings.values():
            self.assertIsInstance(name, str)
            self.assertTrue(name.strip())
        self.assertNotEqual(
            settings["openai_node_name"].casefold(),
            settings["johnshall_proxy_node_name"].casefold(),
        )
        self.assertEqual(build.CONFIG.name, "Shadowrocket_Johnshall_OpenAI.conf")

    def test_node_names_can_change_without_changing_tests(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "user-settings.json"
            for names in (
                {"openai_node_name": "日本JP-1", "johnshall_proxy_node_name": "韩国KR-1"},
                {"openai_node_name": "美国US", "johnshall_proxy_node_name": "新加坡SG"},
            ):
                path.write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
                with self.subTest(names=names):
                    self.assertEqual(build.load_settings(path), names)

    def test_exact_node_name_and_dns_escaping(self):
        settings = {"openai_node_name": "🛰️ OpenAI 出口", "johnshall_proxy_node_name": "🌐 常规代理出口"}
        dns = build.render_dns(settings)
        self.assertIn("#proxy=" + quote(settings["johnshall_proxy_node_name"], safe=""), dns)
        self.assertNotIn("#proxy=" + quote(settings["openai_node_name"], safe=""), dns)
        self.assertIn("dns-server = https://dns.google/dns-query#proxy=" + quote(settings["johnshall_proxy_node_name"], safe=""), dns)
        self.assertIn("direct-dns-server = https://dns.alidns.com/dns-query#no-h3", dns)
        self.assertEqual(
            [line for line in dns.splitlines() if line.startswith("fallback-dns-server =")],
            ["fallback-dns-server = https://dns.alidns.com/dns-query#no-h3,https://doh.pub/dns-query#no-h3"],
        )
        self.assertIn("proxy-dns-server = https://dns.alidns.com/dns-query#no-h3", dns)
        self.assertIn("dns-fallback-system = false", dns)
        self.assertNotIn("fallback-dns-server = system", dns)

    def test_settings_fail_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "user-settings.json"
            for invalid in [
                {"openai_node_name": ""},
                {"openai_node_name": "PROXY"},
                {"openai_node_name": "日本JP", "johnshall_proxy_node_name": "日本JP"},
                {"openai_node_name": "bad,syntax"},
                {"openai_node_name": "bad\\name"},
                {"openai_node_name": "bad\n[Rule]"},
                {"openai_node_name": "JP", "johnshall_proxy_node_name": "KR", "extra_policy_name": "JP"},
            ]:
                data = dict(build.load_settings())
                data.update(invalid)
                path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    build.load_settings(path)

    def test_build_uses_nodes_directly_no_groups(self):
        upstream = (
            "# synthetic test config\n"
            "[General]\ndns-server = https://old.example/dns-query\n"
            "[Rule]\n"
            + "".join(f"DOMAIN-SUFFIX,proxy{i}.example,Proxy\n" for i in range(10001))
            + "".join(f"DOMAIN-SUFFIX,ads{i}.example,Reject\n" for i in range(20001))
            + ("# another upstream entry\n" * 22000)
            + "FINAL,direct\n"
            "[URL Rewrite]\nrewrite\n"
            "[MITM]\nhostname=example\n"
            + build.JOHNSHALL_FOOTER + "\n"
        )
        settings = {"openai_node_name": "美国US-1", "johnshall_proxy_node_name": "新加坡SG-2"}
        output, counts = build.generate(
            upstream,
            ["IP-CIDR,8.8.4.0/24"],
            ["DOMAIN-SUFFIX,chatgpt.com"],
            ["DOMAIN-SUFFIX,openai.com", "DOMAIN-SUFFIX,chatgpt.com"],
            settings=settings,
        )
        self.assertNotIn("[Proxy Group]", output)
        # Manual/automatic duplicate is intentional: independent layers.
        same_rule = "DOMAIN-SUFFIX,chatgpt.com,美国US-1,force-remote-dns"
        self.assertEqual(output.count(same_rule), 2)
        self.assertLess(
            output.index("# [1b] OpenAI automatic rules - public domain rules"),
            output.index("# [2] Independent manual OpenAI fallback"),
        )
        self.assertIn("DOMAIN-SUFFIX,chatgpt.com,美国US-1,force-remote-dns", output)
        self.assertIn("IP-CIDR,8.8.4.0/24,美国US-1,no-resolve", output)
        self.assertIn("DOMAIN-SUFFIX,openai.com,美国US-1,force-remote-dns", output)
        self.assertIn("DOMAIN-SUFFIX,proxy42.example,新加坡SG-2", output)
        self.assertNotIn("DOMAIN-SUFFIX,proxy42.example,新加坡SG-2,force-remote-dns", output)
        self.assertIn("#proxy=" + quote("新加坡SG-2", safe=""), output)
        self.assertNotIn(",Proxy\n", output)
        self.assertEqual(counts["mapped_proxy_to_johnshall_node"], 10001)
        self.assertEqual(counts["retained_ad_rules"], 20001)
        self.assertIn("hostname=example", output)
        self.assertTrue(output.rstrip().endswith(build.JOHNSHALL_FOOTER))

    def test_upstream_sections(self):
        banner, general, rules, tail = build.split_base(
            "# banner\n[General]\nipv6 = false\n"
            "[Rule]\nDOMAIN-SUFFIX,telegram.org,Proxy\nFINAL,direct\n"
            "[URL Rewrite]\nrewrite\n[MITM]\nhostname=foo\n"
        )
        self.assertIn("# banner", banner)
        self.assertIn("ipv6", general)
        self.assertIn("telegram.org,Proxy", rules)
        self.assertIn("[MITM]", tail)


if __name__ == "__main__":
    unittest.main()
