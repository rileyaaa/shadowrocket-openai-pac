"""Regression tests for the four 2026-10-15 audit findings, without network I/O."""
import contextlib
import copy
from datetime import date
import hashlib
import http.client
import io
import json
import re
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build
import build_v2rayn
import notify_telegram
import review_queue


def http_response(body, headers):
    class Socket:
        def makefile(self, *args, **kwargs):
            return io.BytesIO(b"HTTP/1.1 200 OK\r\n" + headers + b"\r\n" + body)
    response = http.client.HTTPResponse(Socket())
    response.begin()
    return response


class DownloadCompletenessTests(unittest.TestCase):
    def test_shared_transport_preserves_independent_requests_and_client_identity(self):
        bodies = [b'a' * 100, b'b' * 100]
        with patch("build.open_https", side_effect=[
                http_response(body, b"Content-Length: 100\r\n") for body in bodies]) as opened:
            self.assertEqual(build.fetch("https://upstream.example/file"), bodies[0])
            self.assertEqual(build_v2rayn.download("https://upstream.example/file"), bodies[1])
        self.assertEqual(opened.call_count, 2)
        self.assertEqual([call.args[0].get_header("User-agent") for call in opened.call_args_list],
                         ["shadowrocket-openai-pac/1.0", "v2rayn-johnshall-openai/1.0"])

    def test_https_redirects_only_at_every_hop(self):
        from urllib.request import Request
        from upstream_integrity import HTTPSOnlyRedirect, open_https
        h = HTTPSOnlyRedirect()
        req = Request('https://source.example/list')
        for url in ('https://mirror.example/list', 'https://cdn.example/list'):
            req = h.redirect_request(req, None, 302, '', {}, url)
            self.assertEqual(req.full_url, url)
        with self.assertRaisesRegex(ValueError, 'HTTPS'):
            h.redirect_request(req, None, 302, '', {}, 'http://source.example/list')
        with patch('upstream_integrity.build_opener') as opener:
            with self.assertRaisesRegex(ValueError, 'HTTPS'):
                open_https(Request('http://source.example/list'), timeout=1)
            opener.assert_not_called()
            open_https(req, timeout=5)
            self.assertIsInstance(opener.call_args.args[0], HTTPSOnlyRedirect)
            opener.return_value.open.assert_called_once_with(req, timeout=5)

    def test_both_clients_reject_plain_http_before_request(self):
        with patch("build.open_https") as opened:
            for fetch in (build.fetch, build_v2rayn.download):
                with self.subTest(fetch=fetch.__name__), self.assertRaisesRegex(ValueError, "HTTPS"):
                    fetch("http://upstream.example/file")
        opened.assert_not_called()

    def test_short_content_length_retries_and_fails(self):
        # This is a real HTTPResponse: read(amt) alone does NOT raise here.
        with patch("build.open_https", side_effect=lambda *a, **kw:
                   http_response(b"x" * 100, b"Content-Length: 1000\r\n")) as download, \
                patch("build.time.sleep"):
            with self.assertRaisesRegex(ValueError, "Truncated response"):
                build.fetch("https://upstream.example/file", minimum=50)
        self.assertEqual(download.call_count, 2)

    def test_valid_length_and_complete_chunked_response(self):
        for body, headers in (
            (b"x" * 100, b"Content-Length: 100\r\n"),
            (b"64\r\n" + b"x" * 100 + b"\r\n0\r\n\r\n", b"Transfer-Encoding: chunked\r\n"),
            (b"x" * 100, b""),
        ):
            with self.subTest(headers=headers), patch("build.open_https",
                    return_value=http_response(body, headers)):
                self.assertEqual(build.fetch("https://upstream.example/file"), b"x" * 100)

    def test_http_206_is_never_a_valid_upstream(self):
        class Partial:
            status = 206
            headers = {'Content-Length': '100', 'Content-Range': 'bytes 0-99/1000'}
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, size):
                return b'x' * 100
        with patch('build.open_https', return_value=Partial()) as fetch, \
                patch('build.time.sleep'):
            with self.assertRaisesRegex(ValueError, 'partial/non-200'):
                build.fetch('https://upstream.example/file')
        self.assertEqual(fetch.call_count, 2)

    def test_truncated_chunked_response_retries_and_fails(self):
        with patch("build.open_https", side_effect=lambda *a, **kw:
                   http_response(b"64\r\n" + b"x" * 80, b"Transfer-Encoding: chunked\r\n")) as download, \
                patch("build.time.sleep"):
            with self.assertRaises(http.client.IncompleteRead):
                build.fetch("https://upstream.example/file")
        self.assertEqual(download.call_count, 2)


class PipelineHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.apple_url = build.RULESET_SOURCES["apple_news"][0]
        cls.base = (
            "# offline Johnshall fixture\n[General]\nipv6 = false\n[Rule]\n"
            + "".join(f"DOMAIN,proxy{i}.example,Proxy\n" for i in range(10001))
            + "".join(f"DOMAIN,ad{i}.example,Reject\n" for i in range(20001))
            + "# preserve source ordering and comments\n" * 22000
            + "DOMAIN,before.example,Proxy\n"
            + f"RULE-SET,{cls.apple_url},Proxy\n"
            + "DOMAIN,after.example,Proxy\nFINAL,direct\n"
            + "[URL Rewrite]\n^http://example.com https://example.com 302\n"
            + "[MITM]\nhostname = example.com\n" + build.JOHNSHALL_FOOTER + "\n"
        ).encode()
        cls.manual = (build.ROOT / "config/manual-openai.rules").read_bytes()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "config").mkdir()
        (self.root / "config/manual-openai.rules").write_bytes(self.manual)
        review_queue.write_json(self.root / "config/review-decisions.json", review_queue.default_policy())
        self.voice = {"prefixes": [{"ipv4Prefix": f"8.8.4.{i}/32"} for i in range(1, 6)]}
        domains = ["openai.com", "chatgpt.com", "oaistatic.com", "oaiusercontent.com",
                   "oaistatsig.com", "sora.com", "crixet.com", "chat.com",
                   "chatgpt.site", "openai.fm"]
        self.sources = {
            build.BASE_URL: self.base,
            build.VOICE_URL: json.dumps(self.voice).encode(),
            self.apple_url: b"# NAME: AppleNews\n# TOTAL: 2\nDOMAIN,gspe1-ssl.ls.apple.com\nDOMAIN,news-client-search.apple.com\n",
        }
        for name, (url, fmt) in build.DOMAIN_SOURCES.items():
            prefix = {"meta": "+.", "typed": "DOMAIN-SUFFIX,", "v2fly": ""}[fmt]
            self.sources[url] = "\n".join(prefix + domain for domain in domains).encode()
        for patcher in (
            patch.object(build, "ROOT", self.root),
            patch.object(build, "CONFIG", self.root / "Shadowrocket_Johnshall_OpenAI.conf"),
            patch.object(build, "load_settings", return_value={
                "openai_node_name": "OpenAI Test", "johnshall_proxy_node_name": "General Test"}),
            patch.object(build, "fetch", side_effect=lambda url, *a, **kw: self.sources[url]),
            patch.object(sys, "argv", ["build.py", "--report-file", str(self.root / "report.json")]),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_build(self):
        with contextlib.redirect_stdout(io.StringIO()):
            build.run()

    def published_files(self):
        return {str(path.relative_to(self.root)): path.read_bytes()
                for path in self.root.rglob("*") if path.is_file()}

    def test_johnshall_ad_decrease_needs_exact_reviewed_release_blob(self):
        # The regular fixture has 20,001 rejects. Start with 30,001 so a
        # 5,500-rule reduction stays above generate()'s hard safety minimum.
        extra = b"".join(
            f"DOMAIN,extrabad{i}.example,Reject\n".encode() for i in range(10000)
        )
        initial = self.base.replace(b"DOMAIN,before.example,Proxy\n",
                                    extra + b"DOMAIN,before.example,Proxy\n")
        self.sources[build.BASE_URL] = initial
        self.run_build()
        previous_state = json.loads((self.root / "data/sources.json").read_text())
        previous_files = self.published_files()
        dropped = b"".join(
            f"DOMAIN,extrabad{i}.example,Reject\n".encode() for i in range(5500)
        )
        after = initial.replace(dropped, b"")
        self.sources[build.BASE_URL] = after
        with self.assertRaisesRegex(ValueError, "UPSTREAM ANOMALY"):
            self.run_build()
        self.assertEqual(self.published_files(), previous_files)

        def git_blob_sha(raw):
            return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()

        approval = {
            "version": 1,
            "reviewed_at": "2026-10-28",
            "source_url": build.BASE_URL,
            "upstream_commit": "test-repo-fixture",
            "approved_git_blob_sha1": "0" * 40,
            "previous_source_sha256": previous_state["sources"]["johnshall"]["sha256"],
            "previous_retained_ad_rules": 30001,
            "approved_retained_ad_rules": 24501,
            "previous_mapped_proxy_rules": previous_state["statistics"]["mapped_proxy_to_johnshall_node"],
            "approved_mapped_proxy_rules": previous_state["statistics"]["mapped_proxy_to_johnshall_node"],
            "source_build_line": "# offline Johnshall fixture",
            "review_reason": "Approved fixed offline fixture ad drop",
        }
        path = self.root / "config/reviewed-johnshall-ad-decrease.json"
        path.write_text(json.dumps(approval))
        with self.assertRaisesRegex(ValueError, "UPSTREAM ANOMALY"):
            self.run_build()
        approval["approved_git_blob_sha1"] = git_blob_sha(after)
        path.write_text(json.dumps(approval))
        self.run_build()
        updated = json.loads((self.root / "data/sources.json").read_text())
        self.assertEqual(updated["statistics"]["retained_ad_rules"], 24501)
        self.assertEqual(updated["statistics"]["mapped_proxy_to_johnshall_node"],
                         previous_state["statistics"]["mapped_proxy_to_johnshall_node"])
        self.assertEqual(updated["sources"]["johnshall"]["sha256"],
                         hashlib.sha256(after).hexdigest())
        self.assertIn("DOMAIN,before.example,General Test", build.CONFIG.read_text())
        # The next run uses the newly published baseline normally, without
        # needing to reauthorize the one-time ad-list reduction.
        self.run_build()
        self.assertFalse(json.loads((self.root / "report.json").read_text())["config_changed"])

    def test_voice_same_count_total_replacement_is_blocked(self):
        self.run_build()
        before = self.published_files()
        self.sources[build.VOICE_URL] = json.dumps({'prefixes': [
            {'ipv4Prefix': f'9.9.9.{i}/32'} for i in range(1, 6)
        ]}).encode()
        with self.assertRaisesRegex(ValueError, 'VOICE COVERAGE ANOMALY'):
            self.run_build()
        self.assertEqual(before, self.published_files())

    def test_voice_same_count_expansion_preserves_published_files(self):
        self.run_build()
        before = self.published_files()
        for cidr in ("8.0.0.0/8", "8.8.4.0/24", "8.8.4.1/24"):
            voice = copy.deepcopy(self.voice)
            voice["prefixes"][0]["ipv4Prefix"] = cidr
            self.sources[build.VOICE_URL] = json.dumps(voice).encode()
            with self.subTest(cidr=cidr), self.assertRaises(ValueError):
                self.run_build()
            self.assertEqual(self.published_files(), before)

    def test_voice_new_family_and_missing_baseline_require_review(self):
        self.run_build()
        before = self.published_files()
        voice = copy.deepcopy(self.voice)
        voice["prefixes"].append({"ipv6Prefix": "2001:4860:4860::8888/128"})
        self.sources[build.VOICE_URL] = json.dumps(voice).encode()
        with self.assertRaisesRegex(ValueError, "VOICE COVERAGE ANOMALY"):
            self.run_build()
        self.assertEqual(self.published_files(), before)
        self.sources[build.VOICE_URL] = json.dumps(self.voice).encode()
        (self.root / "rules/openai-auto.list").unlink()
        with self.assertRaisesRegex(ValueError, "baseline is missing"):
            self.run_build()

    def test_exact_reviewed_voice_host_expansion_succeeds_with_all_guards(self):
        self.run_build()
        old_state = json.loads((self.root / "data/sources.json").read_text())
        old_auto = (self.root / "rules/openai-auto.list").read_text()
        extended = copy.deepcopy(self.voice)
        extended["creationTime"] = "2026-10-27T22:28:21.782457+00:00"
        extended["prefixes"].extend(
            {"ipv4Prefix": f"8.8.5.{i}/32"} for i in range(1, 8)
        )
        new_raw = json.dumps(extended).encode()
        self.sources[build.VOICE_URL] = new_raw
        before_files = self.published_files()
        with self.assertRaisesRegex(ValueError, "VOICE COVERAGE ANOMALY"):
            self.run_build()
        self.assertEqual(self.published_files(), before_files)

        approval = {
            "version": 1,
            "reviewed_at": "2026-10-28",
            "source_url": build.VOICE_URL,
            "previous_voice_sha256": old_state["sources"]["voice"]["sha256"],
            "approved_voice_sha256": hashlib.sha256(new_raw).hexdigest(),
            "creation_time": extended["creationTime"],
            "previous_ipv4_addresses": 5,
            "approved_ipv4_addresses": 12,
            "review_reason": "12 exact IPv4 /32 hosts; old five preserved",
        }
        review_path = self.root / "config/reviewed-voice-expansion.json"
        review_path.write_text(json.dumps(approval))
        self.assertTrue(build.is_reviewed_voice_expansion(
            build.parse_voice(new_raw), old_auto, new_raw, old_state
        ))
        self.run_build()
        updated = json.loads((self.root / "data/sources.json").read_text())
        self.assertEqual(updated["statistics"]["voice_ipv4_addresses"], 12)
        self.assertEqual(updated["statistics"]["voice_prefixes"], 12)
        self.assertEqual(updated["sources"]["voice"]["sha256"],
                         hashlib.sha256(new_raw).hexdigest())
        self.assertIn("IP-CIDR,8.8.5.7/32,OpenAI Test,no-resolve",
                      build.CONFIG.read_text())
        # Original routing labels and all unrelated rules remain unchanged.
        self.assertIn("DOMAIN,before.example,General Test", build.CONFIG.read_text())
        self.assertIn("DOMAIN,after.example,General Test", build.CONFIG.read_text())
        # Once the reviewed 12-host batch is published, subsequent normal
        # syncs succeed on the updated baseline without a special bypass.
        self.run_build()
        self.assertFalse(json.loads((self.root / "report.json").read_text())["config_changed"])

    def test_reviewed_voice_approval_rejects_mismatch_or_broad_cidrs(self):
        self.run_build()
        old_state = json.loads((self.root / "data/sources.json").read_text())
        old_auto = (self.root / "rules/openai-auto.list").read_text()
        extended = copy.deepcopy(self.voice)
        extended["creationTime"] = "2026-10-27T22:28:21.782457+00:00"
        extended["prefixes"].extend(
            {"ipv4Prefix": f"8.8.5.{i}/32"} for i in range(1, 8)
        )
        new_raw = json.dumps(extended).encode()
        self.sources[build.VOICE_URL] = new_raw
        approval = {
            "version": 1,
            "reviewed_at": "2026-10-28",
            "source_url": build.VOICE_URL,
            "previous_voice_sha256": old_state["sources"]["voice"]["sha256"],
            "approved_voice_sha256": "0" * 64,
            "creation_time": extended["creationTime"],
            "previous_ipv4_addresses": 5,
            "approved_ipv4_addresses": 12,
            "review_reason": "Test fixture only",
        }
        approval_path = self.root / "config/reviewed-voice-expansion.json"
        previous = self.published_files()
        approval_path.write_text(json.dumps(approval))
        with self.assertRaisesRegex(ValueError, "VOICE COVERAGE ANOMALY"):
            self.run_build()
        self.assertTrue(all(path in self.published_files() for path in previous))
        approval["approved_voice_sha256"] = hashlib.sha256(new_raw).hexdigest()
        approval["previous_voice_sha256"] = "0" * 64
        approval_path.write_text(json.dumps(approval))
        with self.assertRaisesRegex(ValueError, "VOICE COVERAGE ANOMALY"):
            self.run_build()
        approval["previous_voice_sha256"] = old_state["sources"]["voice"]["sha256"]
        approval_path.write_text(json.dumps(approval))
        removed_one = copy.deepcopy(extended)
        removed_one["prefixes"] = [
            x for x in removed_one["prefixes"] if x["ipv4Prefix"] != "8.8.4.1/32"
        ]
        removed_raw = json.dumps(removed_one).encode()
        approval["approved_voice_sha256"] = hashlib.sha256(removed_raw).hexdigest()
        approval["approved_ipv4_addresses"] = 11
        approval_path.write_text(json.dumps(approval))
        self.assertFalse(build.is_reviewed_voice_expansion(
            build.parse_voice(removed_raw), old_auto, removed_raw, old_state
        ))
        broad = copy.deepcopy(extended)
        broad["prefixes"][-1]["ipv4Prefix"] = "8.8.6.0/25"
        broad_raw = json.dumps(broad).encode()
        approval["approved_voice_sha256"] = hashlib.sha256(broad_raw).hexdigest()
        approval["approved_ipv4_addresses"] = 12
        approval_path.write_text(json.dumps(approval))
        self.assertFalse(build.is_reviewed_voice_expansion(
            build.parse_voice(broad_raw), old_auto, broad_raw, old_state
        ))

    def test_voice_expansion_error_reports_exact_cidr_diff_without_publishing(self):
        self.run_build()
        before = self.published_files()
        self.voice["prefixes"][0]["ipv4Prefix"] = "8.8.4.0/25"
        self.sources[build.VOICE_URL] = json.dumps(self.voice).encode()
        with self.assertRaisesRegex(ValueError, "VOICE COVERAGE ANOMALY") as raised:
            self.run_build()
        message = str(raised.exception)
        self.assertIn("added(1): IP-CIDR,8.8.4.0/25", message)
        self.assertIn("removed(1): IP-CIDR,8.8.4.1/32", message)
        self.assertEqual(self.published_files(), before)

    def test_voice_rotation_is_allowed_and_overlaps_count_once(self):
        self.run_build()
        voice = copy.deepcopy(self.voice)
        voice["prefixes"][0]["ipv4Prefix"] = "8.8.8.8/32"
        self.sources[build.VOICE_URL] = json.dumps(voice).encode()
        self.run_build()
        state = json.loads((self.root / "data/sources.json").read_text())
        self.assertEqual(state["statistics"]["voice_ipv4_addresses"], 5)
        self.assertEqual(build.voice_address_counts([
            "IP-CIDR,8.8.4.0/24", "IP-CIDR,8.8.4.1/32",
            "IP-CIDR6,2001:4860:4860::8888/128",
        ]), {"voice_ipv4_addresses": 256, "voice_ipv6_addresses": 1})

    def test_voice_rejects_wrong_family_and_broad_ipv6(self):
        for entry in ({"ipv4Prefix": "2001:4860:4860::8888/128"},
                      {"ipv6Prefix": "8.8.8.8/32"}, {"ipv6Prefix": "2001:4860::/32"}):
            voice = copy.deepcopy(self.voice)
            voice["prefixes"].append(entry)
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                build.parse_voice(json.dumps(voice).encode())

    def test_unparsed_rules_reach_report_with_source_but_never_config(self):
        self.run_build()
        v2fly_url = build.DOMAIN_SOURCES["v2fly"][0]
        candidates = [r"regexp:^new-openai-\d+\.vendor\.example$", "include:new-vendor", "keyword:openai"]
        self.sources[v2fly_url] += ("\n" + "\n".join(candidates) + "\ndomain:chatgpt.com\n").encode()
        typed_url = build.DOMAIN_SOURCES["acl4ssr"][0]
        self.sources[typed_url] += b"\nIP-ASN,20473,no-resolve\n"
        self.run_build()
        report = json.loads((self.root / "report.json").read_text())
        actual = {item["rule"]: item["sources"] for item in report["new_excluded_candidates"]}
        self.assertEqual(actual, {rule: ["v2fly"] for rule in candidates})
        self.assertEqual(report["manual_review_counts"]["official_ip_only"], 1)
        self.assertIn("IP-ASN,20473,no-resolve", (self.root / "data/review-queue.md").read_text())
        output = build.CONFIG.read_text()
        message = notify_telegram.format_report(report, "push", "test/repo", "")
        for rule in candidates:
            self.assertIn(rule, message)
            self.assertNotIn(rule, output)
        self.assertIn("DOMAIN-SUFFIX,chatgpt.com,OpenAI Test", output)
        review_queue.acknowledge(report, self.root / "data/review-notifications.json")
        self.run_build()
        self.assertEqual(json.loads((self.root / "report.json").read_text())["new_excluded_candidates"], [])

    def test_bad_review_config_keeps_previous_valid_subscription(self):
        self.run_build()
        (self.root / "config/review-decisions.json").write_text("invalid JSON")
        self.sources[self.apple_url] = self.sources[self.apple_url].replace(b"news-client-search", b"news-new-search")
        before = self.published_files()
        with self.assertRaises(ValueError):
            self.run_build()
        self.assertEqual(self.published_files(), before)

    def test_missing_review_config_keeps_previous_valid_subscription(self):
        self.run_build()
        (self.root / "config/review-decisions.json").unlink()
        before = self.published_files()
        with self.assertRaises(FileNotFoundError):
            self.run_build()
        self.assertEqual(self.published_files(), before)

    def test_manual_rejection_changes_report_but_not_routing(self):
        self.run_build()
        before_config = build.CONFIG.read_bytes()
        before_auto = (self.root / "rules/openai-auto.list").read_bytes()
        source = build.DOMAIN_SOURCES["acl4ssr"][0]
        candidate = "DOMAIN-SUFFIX,auth0.com"
        self.sources[source] += ("\n" + candidate + "\n").encode()
        self.run_build()  # Refresh the published review candidates.
        review_queue.record_rejection(self.root / "config/review-decisions.json",
                                      candidate, "社区共享域名，暂不放行", on=date(2026, 10, 15))
        with patch.object(review_queue, "today", return_value=date(2026, 10, 15)):
            self.run_build()
        report = json.loads((self.root / "report.json").read_text())
        self.assertTrue(report["review_decisions_changed"])
        self.assertFalse(report["config_changed"])
        self.assertEqual(build.CONFIG.read_bytes(), before_config)
        self.assertEqual((self.root / "rules/openai-auto.list").read_bytes(), before_auto)
        text = notify_telegram.format_report(report, "workflow_dispatch", "test/repo", "")
        self.assertIn("人工审核记录文件已变更，分流配置无变化", text)
        self.run_build()
        repeated = json.loads((self.root / "report.json").read_text())
        self.assertFalse(repeated["review_decisions_changed"])

    def test_expiring_rejection_reaches_report_without_changing_routes(self):
        self.run_build()
        before = build.CONFIG.read_bytes()
        candidate = "DOMAIN,unverified.vendor.example"
        typed_url = build.DOMAIN_SOURCES["acl4ssr"][0]
        self.sources[typed_url] += ("\n" + candidate + "\n").encode()
        # Publish the candidate to the review queue before recording a rejection.
        self.run_build()
        review_queue.record_rejection(self.root / "config/review-decisions.json", candidate,
                                      "暂缺依据", on=date(2026, 1, 31))
        with patch.object(review_queue, "today", return_value=date(2026, 7, 30)):
            self.run_build()
        early = json.loads((self.root / "report.json").read_text())
        self.assertEqual(early["review_due_candidates"], [])
        self.assertEqual(early["new_excluded_candidates"], [])
        with patch.object(review_queue, "today", return_value=date(2026, 7, 31)):
            self.run_build()
        due = json.loads((self.root / "report.json").read_text())
        self.assertEqual(due["review_due_candidates"][0]["rule"], candidate)
        message = notify_telegram.format_report(due, "schedule", "test/repo", "")
        self.assertIn("到期复审", message)
        self.assertIn(candidate, message)
        self.assertEqual(build.CONFIG.read_bytes(), before)

    def test_missing_footer_or_mitm_preserves_published_files(self):
        self.run_build()
        before = self.published_files()
        for corrupted in (
            self.base.split(b"[MITM]", 1)[0] + b"[MITM]\n",
            self.base.replace(b"hostname = example.com\n", b""),
        ):
            self.sources[build.BASE_URL] = corrupted
            with self.assertRaises(ValueError):
                self.run_build()
            self.assertEqual(self.published_files(), before)

    def test_duplicate_ordinary_proxy_and_unknown_rule_do_not_publish(self):
        self.run_build()
        previous = self.published_files()
        duplicate = re.sub(rb'DOMAIN,proxy\d+\.example,Proxy',
                           b'DOMAIN,one-proxy.example,Proxy', self.base)
        self.sources[build.BASE_URL] = duplicate
        with self.assertRaisesRegex(ValueError, 'unique coverage collapsed'):
            self.run_build()
        self.assertEqual(previous, self.published_files())
        self.sources[build.BASE_URL] = self.base.replace(
            b'DOMAIN,before.example,Proxy\n',
            b'UNKNOWN-TYPE,custom.example,Proxy\nDOMAIN,before.example,Proxy\n')
        with self.assertRaisesRegex(ValueError, 'Unsupported|Unsupported rule type'):
            self.run_build()
        self.assertEqual(previous, self.published_files())

    def test_proxy_mapping_preserves_matches_comments_and_source_statistics(self):
        self.sources[build.BASE_URL] = self.base.replace(
            b'DOMAIN,before.example,Proxy\n',
            b'DOMAIN-KEYWORD,proxy,DIRECT\nDOMAIN-KEYWORD,reject,Proxy\n'
            b'; DOMAIN,comment.example,Proxy\n'
            b'DOMAIN,before.example, Proxy\nDOMAIN,extra-ad.example,REJECT-DROP\n')
        self.run_build()
        output = build.CONFIG.read_text()
        self.assertIn('DOMAIN-KEYWORD,proxy,DIRECT\n', output)
        self.assertIn('DOMAIN-KEYWORD,reject,General Test\n', output)
        self.assertIn('; DOMAIN,comment.example,Proxy\n', output)
        self.assertIn('DOMAIN,before.example, General Test\n', output)
        stats = json.loads((self.root / 'data/sources.json').read_text())['statistics']
        self.assertEqual(stats['mapped_proxy_to_johnshall_node'], 10005)
        self.assertEqual(stats['retained_ad_rules'], 20002)

    def test_external_ruleset_is_inlined_at_same_position_and_hashed(self):
        self.run_build()
        output = build.CONFIG.read_text()
        self.assertNotIn("\nRULE-SET,", output)
        first = output.index("DOMAIN,before.example,General Test")
        middle = output.index("DOMAIN,gspe1-ssl.ls.apple.com,General Test")
        last = output.index("DOMAIN,after.example,General Test")
        self.assertLess(first, middle)
        self.assertLess(middle, last)
        state = json.loads((self.root / "data/sources.json").read_text())
        source = state["sources"]["apple_news"]
        self.assertEqual(source["rule_count"], 2)
        self.assertEqual(source["sha256"], hashlib.sha256(self.sources[self.apple_url]).hexdigest())
        self.assertEqual((self.root / "rules/johnshall-apple-news.list").read_bytes(), self.sources[self.apple_url])
        self.sources[self.apple_url] = self.sources[self.apple_url].replace(b"news-client-search", b"news-new-search")
        self.run_build()
        report = json.loads((self.root / "report.json").read_text())
        self.assertEqual(report["changed_sources"], ["apple_news"])
        self.assertTrue(report["config_changed"])

    def test_external_ruleset_bad_data_and_new_dependencies_block_publication(self):
        self.run_build()
        before = self.published_files()
        original = self.sources[self.apple_url]
        for invalid in (
            b"# TOTAL: 2\nDOMAIN,example.com\n",  # truncated source
            b"# TOTAL: 1\nDOMAIN,example.com\n",  # unexpected 50% shrink
            b"# TOTAL: 2\nDOMAIN,example.com,DIRECT\nDOMAIN,other.example\n",
            b"# TOTAL: 2\nRULE-SET,https://unreviewed.example/list,Proxy\nDOMAIN,other.example\n",
        ):
            self.sources[self.apple_url] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.run_build()
            self.assertEqual(self.published_files(), before)
        self.sources[self.apple_url] = original
        self.sources[build.BASE_URL] = self.base.replace(self.apple_url.encode(), b"https://unreviewed.example/list")
        with self.assertRaisesRegex(ValueError, "Unreviewed or unavailable"):
            self.run_build()
        self.assertEqual(self.published_files(), before)


if __name__ == "__main__":
    unittest.main()
