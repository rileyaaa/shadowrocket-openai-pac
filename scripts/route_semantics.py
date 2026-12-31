"""Independent static checks of the actual serialized routing artifacts.

Only explicit hostname/IP/process matches are checked; DNS, opaque geodata,
client capture and rewrite/MITM behavior require real client testing.
"""
from __future__ import annotations
import fnmatch
import hashlib
import ipaddress
import json
import custom_routes
import re

# Business-entry witnesses only: do not infer additional routing permissions
# from this list. Shared login/payment/CDN targets are not automatically AI-only.
CORE_HOSTS = ('chatgpt.com', 'api.openai.com', 'auth.openai.com',
              'chatgpt.livekit.cloud', 'host.livekit.cloud', 'turn.livekit.cloud',
              'events.oaistatsig.com', 'chatgpt.site', 'auth0.openai.com', 'cdn.platform.openai.com',
              'sso.claude.com', 'mcp-proxy.anthropic.com', 'files.frame.claudeusercontent.com',
              'ws.chatgpt.com', 'cdn.oaistatic.com', 'files.oaiusercontent.com',
              'sora.com', 'gemini.google.com', 'generativelanguage.googleapis.com',
              'aistudio.google.com', 'ai.studio', 'cloudaicompanion.googleapis.com',
              'notebooklm.google.com', 'antigravity.google.com',
              'claude.ai', 'api.anthropic.com', 'platform.claude.com',
              'downloads.claude.ai', 'bridge.claudeusercontent.com',
              'ai.dev', 'alkalimakersuiteapplets.pa.clients6.google.com',
              'claudeacademy.com', 'www.claudeacademy.com')
# Validate newly built artifacts, including earlier ad matches. Tests can still
# replay the previously published baseline during a rolling rule update.
GOOGLE_AI_HOSTS = ('geminiweb-pa.googleapis.com', 'geminiweb-pa.clients.google.com',
                   'geminiweb-pa.clients6.google.com', 'gemini.gstatic.com',
                   'stitch.google.com', 'stitch.googleapis.com')
RELEASE_HOSTS = CORE_HOSTS + GOOGLE_AI_HOSTS
# Common non-target DNS witnesses: both real business endpoints and synthetic
# sibling/label-boundary cases. These must never hit an AI/BitBrowser domain
# overlay, even if Johnshall would independently choose the same proxy tag.
PROTECTED_HOSTS = (
    'other.ai.dev', 'other.claudeacademy.com', 'other.antigravity.google.com',
    'g.ai', 'openaifoundation.org', 'cloudconsole-pa.clients6.google.com',
    'people-pa.clients6.google.com', 'other.static.usercontent.goog',
    'other.aicode.clients.google.com', 'other.alkalimakersuiteapplets.pa.clients6.google.com',
    'google.com', 'googleapis.com', 'gstatic.com', 'googleusercontent.com',
    'www.googleapis.com', 'apis.google.com', 'content-autofill.googleapis.com',
    'maps.gstatic.com', 'optimizationguide-pa.googleapis.com', 'www.gstatic.com',
    'github.com', 'api.github.com', 'raw.githubusercontent.com', 'registry.npmjs.org',
    'hcaptcha.com', 'www.hcaptcha.com', 'bitbrowser.com', 'api.ipify.org',
    'www.baidu.com', 'www.qq.com', 'www.taobao.com', 't.me', 'www.facebook.com',
    'www.google.com', 'mail.google.com', 'accounts.google.com',
    'www.instagram.com', 'static.fbcdn.net', 'www.whatsapp.com', 'www.meta.com',
    'lh5.googleusercontent.com', 'ogs.google.com', 'www.google.cn',
    'other.geminiweb-pa.googleapis.com', 'other.stitch.google.com',
    'other.stitch.googleapis.com', 'geminiweb-pa.googleapis.com.example',
    'drive.google.com', 'docs.google.com', 'calendar.google.com',
    'play.google.com', 'maps.googleapis.com', 'www.youtube.com',
    'oauth2.googleapis.com', 'serviceusage.googleapis.com', 'people.googleapis.com',
    'fonts.googleapis.com', 'fonts.gstatic.com', 'ssl.gstatic.com',
    'lh3.googleusercontent.com', 'storage.googleapis.com', 'cloud.google.com',
    'jnn-pa.googleapis.com', 'waa-pa.clients6.google.com',
    'geller-pa.googleapis.com', 'proactivebackend-pa.googleapis.com',
    'api.stripe.com', 'dashboard.stripe.com', 'auth0.com',
    'tenant.sentry.io', 'o999999.ingest.us.sentry.io',
    'api.datadoghq.com', 'static.cloudflareinsights.com', 'www.cloudflare.com',
    'tenant.workos.com', 'other-project.vercel.app', 'other-tenant.run.app',
    'other-tenant.us-central1.run.app', 'other-account.blob.core.windows.net',
    'other-service.webpubsub.azure.com', 'other-service.azureedge.net',
    'sub.generativelanguage.googleapis.com', 'sub.cloudaicompanion.googleapis.com',
    'sub.challenges.cloudflare.com', 'sub.openaiapi-site.azureedge.net',
    'sub.js.stripe.com', 'notopenai.com', 'openai.com.example',
    'gemini.google.com.example', 'claude.ai.example',
)
# These shared endpoints are explicit v2rayN-only user
# exceptions. Do not silently remove them, or allow them to leak into SR.
PC_SHARED_HOSTS = ('api.statsig.com', 'statsigapi.net', 'events.statsigapi.net',
                   'featuregates.org', 'featureassets.org', 'prodregistryv2.org',
                   'browser-intake-datadoghq.com')
SHADOW_ONLY_PROTECTED = PC_SHARED_HOSTS + (
    'ip-api.com', 'todetect.net', 'bitbrowser.cn', 'bitbrowser.net', 'bitbrowser.ru',
    'todetect.cn', 'ip123.in', 'ip234.in', 'chuhai2345.com', 'lumtest.com', 'brdtest.com')

def domain_match(value, host):
    kind, _, pattern = value.partition(':')
    if kind == 'full':
        return host == pattern
    if kind == 'domain':
        return host == pattern or host.endswith('.' + pattern)
    if kind == 'keyword':
        return pattern in host
    if kind == 'regexp':
        try:
            return bool(re.search(pattern, host))
        except re.error as exc:
            raise ValueError('Invalid explicit final route regexp') from exc
    return False  # Opaque geosite data is not statically evaluated.

def first_domain(rows, host):
    for values, action in rows:
        if any(domain_match(value, host) for value in values):
            return action
    return 'direct'

def require_hosts(rows, action, hosts=CORE_HOSTS):
    for host in hosts:
        if first_domain(rows, host) != action:
            raise ValueError('Final routing semantic check failed for ' + host)

def require_isolation(overlay, baseline, hosts):
    """Prove that protected hosts cannot enter the added domain overlay."""
    # If no overlay rule matches, the baseline is necessarily unchanged for
    # these explicit-domain witnesses. Scanning all ~83k baseline rules twice
    # per host cannot add information. Keep the existing call interface.
    for host in hosts:
        if any(domain_match(value, host) for values, _ in overlay for value in values):
            raise ValueError('Non-target host intercepted by dedicated layer: ' + host)


SHADOW_LAYERS = (
    '# [1a] OpenAI automatic rules - official Voice destination IPs',
    '# [1b] OpenAI automatic rules - public domain rules',
    '# [2] OpenAI reviewed additions',
    '# GEMINI first-party and exact shared dependencies',
    '# CLAUDE first-party and exact shared dependencies',
)


def verify_shadow_layers(dedicated_body, expected_layers):
    """Keep reviewed upstream and patch sections in original order."""
    observed = []
    for line in dedicated_body.splitlines():
        line = line.strip()
        if line in SHADOW_LAYERS:
            observed.append((line, []))
        elif line and not line.startswith(('#', ';')):
            if not observed:
                raise ValueError('Shadowrocket rule before dedicated layer marker')
            parts = line.split(',')
            if len(parts) < 3:
                raise ValueError('Malformed Shadowrocket dedicated layer rule')
            observed[-1][1].append(','.join(parts[:2]))
    if [marker for marker, _ in observed] != list(SHADOW_LAYERS):
        raise ValueError('Shadowrocket dedicated layer order or boundary changed')
    for (marker, actual), expected in zip(observed, expected_layers, strict=True):
        if actual != list(expected):
            raise ValueError('Shadowrocket dedicated layer differs from reviewed inputs: ' + marker)


def reviewed_domain_sets(client, root, report):
    """Use the reviewed inputs plus fresh observations, never an output count.

    Independently check allowlist scope and compare exact serialized domain
    sets. This catches accidental additions, broadened types and omissions.
    """
    import build as legacy
    import ai_services
    import v2rayn_core as core
    from build_v2rayn import parse_user_extra, selected_bitbrowser_domains
    manual = set(legacy.parse_manual(root / 'config/manual-openai.rules'))
    def reviewed_rules(value):
        if not isinstance(value, list) or any(
                not isinstance(rule, str) or rule.count(',') != 1 for rule in value):
            raise ValueError('Malformed reviewed domain rules in build report')
        return set(value)

    openai = reviewed_rules(report['openai_observation']['common_rules'])
    if not all(rule in manual or legacy.is_openai_specific_rule(rule) for rule in openai):
        raise ValueError('Unreviewed common OpenAI scope in build report')
    if not all(any(legacy.domain_rule_covers(active, rule) for active in openai)
               for rule in manual):
        raise ValueError('Missing reviewed OpenAI manual coverage')
    legacy.check_openai_rejections(sorted(openai), root)
    supplemental = ai_services.load_manual((root / 'config/ai-services.rules').read_text(encoding='utf-8'))
    approved = {}
    for service in ('gemini', 'claude'):
        rules = reviewed_rules(report['ai_approved_rules'][service])
        for rule in rules:
            kind, host = rule.split(',', 1)
            if rule not in supplemental[service] and (
                    not ai_services.is_approved(service, kind, host)
                    or ai_services.normalize_approved(service, kind, host) != (kind, host)):
                raise ValueError('Unreviewed or broadened ' + service + ' scope: ' + rule)
        if not all(any(legacy.domain_rule_covers(active, r) for active in rules)
                   for r in supplemental[service]):
            raise ValueError('Missing reviewed manual ' + service + ' coverage')
        approved[service] = rules
    policy = json.loads((root / 'config/ai-review-decisions.json').read_text(encoding='utf-8-sig'))
    ai_services.evaluate_review_policy([], policy)
    ai_services.check_rejection_conflicts(approved, policy)
    if client == 'shadowrocket_ai':
        return openai | approved['gemini'] | approved['claude']
    def converted(rules):
        return {core.as_match(*rule.split(',', 1))[1] for rule in rules}
    extras = parse_user_extra((root / 'config/v2rayn/openai-extra.rules').read_text(encoding='utf-8'))
    bit = core.load_bitbrowser_domains((root / 'data/bitbrowser_domains.txt').read_text(encoding='utf-8'))
    return {
        2: {'domain:' + name for name in selected_bitbrowser_domains(bit)},
        4: converted(openai) | converted(r for r in extras if not any(
            legacy.domain_rule_covers(active, r) for active in openai)),
        5: converted(approved['gemini']),
        6: converted(approved['claude']),
    }


def verify_shadow(text, settings, voice_rules, *, expected_domains=None, expected_layers=None, custom=None):
    node = settings['openai_node_name']
    sections = re.split(r'(?m)^\[(Rule|URL Rewrite)\]\s*$', text)
    if len(sections) != 5:
        raise ValueError('Invalid final Shadowrocket section layout')
    body = sections[2]
    from build import validate_shadow_final
    validate_shadow_final(body.splitlines())
    marker = '# [3] Johnshall full original rules, Proxy mapped to exact configured node'
    if body.count(marker) != 1:
        raise ValueError('Invalid final Shadowrocket AI layer boundary')
    dedicated_body, ordinary = body.split(marker, 1)
    business, _, _ = dedicated_body.partition(custom_routes.MARKER)
    active = custom_routes.remaining(custom, custom_routes.shadow_matches(business, ordinary))
    if dedicated_body != business + custom_routes.shadow_block(active, settings, ordinary):
        raise ValueError('Unexpected Shadowrocket custom domain bindings')
    dedicated_body = business
    if expected_layers is not None:
        verify_shadow_layers(dedicated_body, expected_layers)
    dedicated = [x.strip().split(',') for x in dedicated_body.splitlines()
                 if x.strip() and not x.lstrip().startswith(('#', ';'))]
    expected_voice = {tuple(rule.split(',', 1)) for rule in voice_rules}
    actual_voice = set()
    actual_domains = set()
    domains = []
    mapping = {'DOMAIN': 'full:', 'DOMAIN-SUFFIX': 'domain:', 'DOMAIN-KEYWORD': 'keyword:'}
    for row in dedicated:
        if len(row) < 3 or row[2] != node:
            raise ValueError('Unexpected policy in final Shadowrocket AI layer')
        kind, value = row[:2]
        if kind in ('IP-CIDR', 'IP-CIDR6'):
            if row[3:] != ['no-resolve']:
                raise ValueError('Invalid final Shadowrocket Voice modifiers')
            actual_voice.add((kind, value))
        elif kind in mapping:
            actual_domains.add(kind + ',' + value)
            if row[3:] != ['force-remote-dns']:
                raise ValueError('Invalid final Shadowrocket AI DNS modifier')
            domains.append(([mapping[kind] + value], row[2]))
        elif kind == 'DOMAIN-WILDCARD':
            actual_domains.add(kind + ',' + value)
            if row[3:]:
                raise ValueError('Unexpected final Shadowrocket wildcard modifier')
            domains.append((['regexp:' + fnmatch.translate(value)], row[2]))
        else:
            raise ValueError('Unsupported final Shadowrocket AI rule')
    if actual_voice != expected_voice or not expected_voice:
        raise ValueError('Final Shadowrocket Voice coverage mismatch')
    require_hosts(domains, node, RELEASE_HOSTS)
    if expected_domains is not None and actual_domains != expected_domains:
        raise ValueError('Final Shadowrocket domains differ from reviewed inputs')
    require_isolation(domains, [], PROTECTED_HOSTS + SHADOW_ONLY_PROTECTED)


def require_route_shape(row, field):
    # Conditions in a v2rayN routing object are combined, not alternative.
    # A stray port/network/domain predicate can silently narrow an otherwise
    # correct Voice, local-network, process or fallback match.
    if (not isinstance(row, dict) or
            set(row) - {'remarks', 'outboundTag', 'enabled', field} or
            not {'outboundTag', 'enabled', field} <= set(row)):
        raise ValueError('Unexpected condition in final v2rayN ' + field + ' rule')
    if field != 'port' and (not isinstance(row[field], list) or not row[field] or
                            not all(isinstance(value, str) and value for value in row[field])):
        raise ValueError('Invalid matching values in final v2rayN ' + field + ' rule')


def verify_v2(rules, voice_rules, processes, *, expected_domains=None, custom=None):
    if (not isinstance(rules, list) or len(rules) < 3
            or not all(isinstance(row, dict) for row in rules)):
        raise ValueError('Invalid final v2rayN routing list')
    require_route_shape(rules[0], 'ip')
    require_route_shape(rules[1], 'domain')
    require_route_shape(rules[-1], 'port')
    if rules[0].get('ip') != ['127.0.0.0/8', '::1/128', 'geoip:private'] or rules[0].get('outboundTag') != 'direct':
        raise ValueError('Final v2rayN private network protection changed')
    if rules[1].get('domain') != ['full:localhost', 'domain:localhost.localdomain'] or rules[1].get('outboundTag') != 'direct':
        raise ValueError('Final v2rayN localhost protection changed')
    if rules[-1].get('port') != '0-65535' or rules[-1].get('outboundTag') != 'direct':
        raise ValueError('Final v2rayN fallback changed')
    # Require the exact custom block immediately before the first ordinary rule.
    end = next((i for i, r in enumerate(rules)
                if str(r.get('remarks')).startswith('Johnshall original order / ')), len(rules))
    start = end
    while start and str(rules[start - 1].get('remarks')).startswith('Custom '):
        start -= 1
    active = custom_routes.remaining(custom, (x for row in rules[:start] for x in row.get('domain', [])))
    for row in rules[start:end]:
        require_route_shape(row, 'domain')
    if (rules[start:end] != custom_routes.v2_rows(active)
            or any(row.get('enabled') is not True for row in rules[start:end])):
        raise ValueError('Unexpected v2rayN custom domain bindings')
    rules = rules[:start] + rules[end:]
    ranks = ('Johnshall ads and tracking', 'BitBrowser verified process',
             'BitBrowser selected domains', 'OpenAI official Voice IPs',
             'OpenAI reviewed and user extras', 'Gemini approved rules',
             'Claude approved rules', 'Johnshall original order')
    found = set()
    last_rank = -1
    actual_voice = set()
    actual_processes = set()
    domain_rows = []
    overlay = []
    actual_domains = {2: set(), 4: set(), 5: set(), 6: set()}
    explicit_blocks = []
    for i, row in enumerate(rules):
        if row.get('enabled') is not True:
            raise ValueError('Disabled final v2rayN routing rule')
        action = row.get('outboundTag')
        if i < 2 or i == len(rules) - 1:
            if 'domain' in row:
                domain_rows.append((row['domain'], action))
            continue
        remark = row.get('remarks', '')
        if not isinstance(remark, str):
            raise ValueError('Invalid final v2rayN layer label')
        rank = next((j for j, name in enumerate(ranks) if remark.startswith(name + ' / ')), -1)
        if rank < 0 or rank < last_rank:
            raise ValueError('Unexpected final v2rayN routing layer order')
        last_rank = rank
        found.add(rank)
        if rank in actual_domains:
            require_route_shape(row, 'domain')
            overlay.append((row['domain'], action))
            actual_domains[rank].update(row['domain'])
        elif rank == 1:
            require_route_shape(row, 'process')
        elif rank == 3:
            require_route_shape(row, 'ip')
        else:
            require_route_shape(row, 'domain' if 'domain' in row else 'ip')
            if rank == 7 and action not in ('proxy', 'direct'):
                raise ValueError('Unexpected policy in final v2rayN ordinary layer')
        if 'domain' in row:
            domain_rows.append((row['domain'], action))
        if rank == 0:
            if action != 'block':
                raise ValueError('Unexpected final v2rayN ad policy')
            for value in row.get('ip', []):
                if not value.startswith('geoip:'):
                    explicit_blocks.append(ipaddress.ip_network(value))
        if 1 <= rank <= 6 and action != 'proxy':
            raise ValueError('Unexpected policy in final v2rayN AI/BitBrowser layer')
        if rank == 1:
            actual_processes.update(row.get('process', []))
        if rank == 3:
            actual_voice.update(row.get('ip', []))
    if found != set(range(len(ranks))) or actual_processes != set(processes) or not actual_processes:
        raise ValueError('Missing final v2rayN routing layer or process')
    expected_voice = {str(ipaddress.ip_network(rule.split(',', 1)[1], strict=False)) for rule in voice_rules}
    if actual_voice != expected_voice or not expected_voice:
        raise ValueError('Final v2rayN Voice coverage mismatch')
    for value in actual_voice:
        net = ipaddress.ip_network(value)
        if any(b.version == net.version and b.overlaps(net) for b in explicit_blocks):
            raise ValueError('Final v2rayN Voice IP conflicts with earlier explicit block: ' + value)
    # A core host must match a reviewed AI layer, not merely a generic
    # Johnshall proxy rule or a BitBrowser rule.
    ai_rows = [(sorted(actual_domains[i]), 'proxy') for i in (4, 5, 6)]
    require_hosts(ai_rows, 'proxy', RELEASE_HOSTS)
    require_hosts(domain_rows, 'proxy', RELEASE_HOSTS)
    require_isolation(overlay, [], ('statsig.com', 'www.statsig.com', 'docs.statsig.com',
                                    'console.statsig.com', 'cdn.console.statsig.com'))
    if expected_domains is not None:
        if actual_domains != expected_domains:
            raise ValueError('Final v2rayN domains differ from reviewed inputs')
        require_hosts(ai_rows, 'proxy', PC_SHARED_HOSTS)
    require_isolation(overlay, [], PROTECTED_HOSTS)


def verify_release_routes(client, root, state, report):
    expected = reviewed_domain_sets(client, root, report)
    custom = custom_routes.load(root, v2rayn=client == 'v2rayn')
    if client == 'shadowrocket_ai':
        import build as legacy
        settings = legacy.load_settings(root / 'config/user-settings.json')
        auto_rows = [x.strip() for x in
                     (root / 'rules/openai-auto.list').read_text(encoding='utf-8').splitlines()
                     if x.strip() and not x.lstrip().startswith(('#', ';'))]
        voice = [','.join(x.split(',')[:2]) for x in auto_rows
                 if x.startswith(('IP-CIDR,', 'IP-CIDR6,'))]
        auto = [x for x in auto_rows if not x.startswith(('IP-CIDR,', 'IP-CIDR6,'))]
        auto, manual = legacy.compact_openai_rules(
            auto, legacy.parse_manual(root / 'config/manual-openai.rules'))
        layers = [voice, auto, manual, report['ai_approved_rules']['gemini'],
                  report['ai_approved_rules']['claude']]
        from build_ai_shadowrocket import JOHNSHALL_MARKER
        text = (root / 'Shadowrocket_Johnshall_AI.conf').read_text(encoding='utf-8')
        verify_shadow(text, settings, voice, expected_domains=expected, expected_layers=layers, custom=custom)
        tail = text.partition(JOHNSHALL_MARKER)[2]
        if not tail or hashlib.sha256(tail.encode()).hexdigest() != report.get('johnshall_sha256'):
            raise ValueError('Shadowrocket Johnshall rules or rewrite section changed after mapping')
    else:
        from v2rayn_core import load_processes
        processes = load_processes((root / 'config/v2rayn/verified-processes.txt').read_text(encoding='utf-8'))
        rows = json.loads((root / 'v2rayN_Johnshall_AI.json').read_bytes())
        verify_v2(rows, state['voice_rules'], processes, expected_domains=expected, custom=custom)
        verify_johnshall_rows(rows, report.get('johnshall_sha256'))


def verify_johnshall_rows(rows, expected):
    # Reconstruct both ordered streams from the serialized rules, independently
    # of the compactor. Equal counts alone miss a policy swap or reordered row.
    from v2rayn_core import johnshall_digest
    blocked, ordinary = [], []
    for row in rows:
        layer = row.get('remarks', '').partition(' / ')[0]
        if layer == 'Johnshall ads and tracking':
            entries = blocked
        elif layer == 'Johnshall original order':
            entries = ordinary
        else:
            continue
        field = 'domain' if 'domain' in row else 'ip'
        entries.extend((field, value, row['outboundTag']) for value in row[field])
    if johnshall_digest(blocked, ordinary) != expected:
        raise ValueError('v2rayN Johnshall matches, policies or order differ from source')


def verify_dual(single, dual, names, *, domain_only=False):
    """Compare every field against the verified source, including order and enabled."""
    if domain_only:
        removed = [r for r in single if 'process' in r]
        if not removed or any(r['remarks'] != 'BitBrowser verified process / proxy'
                              or r['outboundTag'] != 'proxy' for r in removed):
            raise ValueError('Unexpected process scope in domain-only source')
        single = [r for r in single if 'process' not in r]
    if not isinstance(dual, list) or len(single) != len(dual):
        raise ValueError('Dual routing object count mismatch')
    ai, ordinary = names
    seen = set()
    for index, (source, actual) in enumerate(zip(single, dual)):
        tag = source['outboundTag']
        if tag == 'proxy':
            tag = ordinary if source['remarks'] in (
                'Johnshall original order / proxy', 'Custom ordinary / proxy') else ai
            seen.add(tag)
        if (not isinstance(actual, dict) or actual.get('enabled') is not True
                or actual != {**source, 'outboundTag': tag}):
            raise ValueError(f'Dual route mismatch at index {index}')
    if seen != {ai, ordinary}:
        raise ValueError('Dual routing requires both fixed exits')
