from pathlib import Path
from datetime import date
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import audit_ai_docs as doc

class OfficialDocsAuditTests(unittest.TestCase):
    def test_extract_first_party_only_from_docs_text(self):
        html='<html><script>tracker.fake.com</script><body>' + ' '.join(
            ['gemini.google.com','jnn-pa.googleapis.com','accounts.google.com','ssl.gstatic.com',
             'www.googleapis.com','lh3.googleusercontent.com','optimizationguide-pa.googleapis.com',
             'play.google.com','fonts.googleapis.com','www.google.com','foo.invalid.test']) + '</body></html>'
        hosts=doc.extract_hosts(html,'gemini')
        self.assertIn('gemini.google.com',hosts)
        self.assertNotIn('tracker.fake.com',hosts)
        self.assertNotIn('foo.invalid.test',hosts)
        self.assertIn('foo.invalid.test', doc.observed_hosts(html) - set(hosts))
        self.assertNotIn('tracker.fake.com', doc.observed_hosts(html))
    def test_two_label_claude_hosts_are_extracted(self):
        html = '<html><body>claude.ai claude.com api.anthropic.com browser-intake-us5-datadoghq.com</body></html>'
        hosts = doc.extract_hosts(html, 'claude')
        self.assertIn('claude.ai', hosts)
        self.assertIn('claude.com', hosts)
        self.assertIn('browser-intake-us5-datadoghq.com', hosts)
        self.assertIn('cdn.claudemcpcontent.com', doc.extract_hosts(html + ' cdn.claudemcpcontent.com', 'claude'))

    def test_bad_docs_never_publish(self):
        with self.assertRaises(ValueError):
            doc.extract_hosts('<html><p>hello</p></html>','gemini')
        with self.assertRaises(ValueError):
            doc.extract_hosts('<html><p>api.anthropic.com</p></html>','claude')
    def test_official_sources_are_bounded_and_are_advisory(self):
        self.assertEqual(set(doc.SOURCES),{'gemini_app_firewall','claude_code_network'})
        self.assertTrue(all(url.startswith('https://') for url, _ in doc.SOURCES.values()))

    def test_partial_or_truncated_official_response_is_rejected(self):
        class Response:
            status = 200
            def __init__(self, headers, body=b'x'*1200):
                self.headers, self.body = headers, body
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, n): return self.body
        for headers, body in [
                ({'Content-Range':'bytes 0-1199/2400'}, b'x'*1200),
                ({'Content-Length':'2400'}, b'x'*1200),
                ({'Content-Length':'invalid'}, b'x'*1200),
                ({'Content-Length':'1200'}, b'\xff'*1200)]:
            with self.subTest(headers=headers), patch.object(doc,'open_https',return_value=Response(headers,body)):
                with self.assertRaises(ValueError):
                    doc.fetch_doc('https://example.invalid/doc')
        with patch.object(doc,'open_https',return_value=Response({'Content-Length':'1200'})):
            self.assertEqual(doc.fetch_doc('https://example.invalid/doc'), 'x'*1200)
        with patch.object(doc,'open_https',return_value=Response({})):
            self.assertEqual(doc.fetch_doc('https://example.invalid/doc'), 'x'*1200)

    def test_daily_check_once_per_taipei_date(self):
        self.assertTrue(doc.scheduled_due(date(2027,5,24),'schedule',{'checked_on':'2027-05-16'}))
        self.assertTrue(doc.scheduled_due(date(2027,5,25),'schedule',{'checked_on':'2027-05-24'}))
        self.assertFalse(doc.scheduled_due(date(2027,5,25),'schedule',{'checked_on':'2027-05-25'}))
        self.assertFalse(doc.scheduled_due(date(2027,5,24),'push',None))

    def test_wildcard_scope_is_not_exact_host_coverage(self):
        self.assertIn('*.api.claude.com', doc.extract_hosts('claude.ai claude.com *.api.claude.com', 'claude'))
        rows = {'shadowrocket_ai':[(['full:api.claude.com'], 'ai')],
                'v2rayn':[(['domain:claude.com'], 'ai')]}
        uncovered = doc.coverage_for(['api.claude.com','*.api.claude.com'], rows)
        self.assertEqual(uncovered['shadowrocket_ai'], ['*.api.claude.com'])
        self.assertEqual(uncovered['v2rayn'], [])

    def test_earlier_block_breaks_exact_and_wildcard_coverage(self):
        rows = [(['full:ads.claude.com'], 'other'), (['domain:claude.com'], 'ai')]
        self.assertFalse(doc.covered('ads.claude.com', rows))
        self.assertFalse(doc.covered('*.claude.com', rows))
        self.assertTrue(doc.covered('api.claude.com', rows))

    def test_desktop_custom_coverage_and_labels(self):
        import json
        import tempfile
        import release_integrity as release
        def row(label, host, tag='proxy'):
            return dict(remarks=label + ' / ' + tag, outboundTag=tag, domain=['full:' + host])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / release.V2_FILES[0]).write_text(json.dumps([
                row('Johnshall ads and tracking', 'blocked.test', 'block'),
                row('Custom AI', 'blocked.test'), row('Custom AI', 'fonts.gstatic.com'),
                row('Custom ordinary', 'ordinary.test'),
                row('Johnshall original order', 'accounts.google.com')]))
            rows = doc.published_overlay('v2rayn', root)
        self.assertTrue(doc.covered('fonts.gstatic.com', rows))
        for host in ('blocked.test', 'ordinary.test', 'accounts.google.com', 'sub.fonts.gstatic.com'):
            self.assertFalse(doc.covered(host, rows))

if __name__=='__main__': unittest.main()
