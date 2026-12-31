"""User-selected domain rules, separate from upstream review permissions."""
from itertools import groupby
from pathlib import Path
import re

import v2rayn_core as core

FILE = 'config/custom-proxy.rules'
ROOT = Path(__file__).resolve().parents[1]
LABELS = {'proxy': 'Custom ordinary', 'ai': 'Custom AI'}
MARKER = '# User-selected proxy domains'
LOCAL = ('localhost', 'localdomain', 'local', 'lan', 'internal', 'home.arpa', 'home', 'in-addr.arpa', 'ip6.arpa')
LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')


# The prefix uniquely identifies the scope of each normalized rule.
KINDS = {'': 'DOMAIN', '*.': 'DOMAIN-WILDCARD', '+.': 'DOMAIN-SUFFIX'}
ALIASES = {'domain,': '', 'full:': '', 'domain-suffix,': '+.', 'domain:': '+.',
           'domain-wildcard,*.': '*.', '*.': '*.', '+.': '+.'}
SHARED = {'google.com', 'googleapis.com', 'gstatic.com', 'googleusercontent.com',
          'github.io', 'pages.dev', 'appspot.com', 'cloudfront.net', 'azure.com',
          'workers.dev', 'vercel.app', 'netlify.app', 'amazonaws.com',
          'run.app', 'web.app', 'firebaseapp.com', 'azureedge.net', 'azurefd.net',
          'blob.core.windows.net', 'cloudflare.net', 'cdn.cloudflare.net',
          'fbcdn.net', 'akamaihd.net', 'akamaized.net', 'fastly.net'}


def split(rule):
    return (rule[:2], rule[2:]) if rule.startswith(('*.', '+.')) else ('', rule)


def priority(rule):
    prefix, host = split(rule)
    return -host.count('.'), list(KINDS).index(prefix)


def parse(text, *, v2rayn=False):
    role = 'proxy'
    hosts = {}
    for number, line in enumerate(text.splitlines(), 1):
        value = line.partition('#')[0].strip()
        if not value.isascii():
            raise ValueError(f'{FILE}:{number}: use ASCII or Punycode')
        value = value.lower()
        if not value:
            continue
        if value in ('[proxy]', '[ai]', '[ai-v2rayn]'):
            role = value[1:-1]
            continue
        prefix = ''
        for alias, scope in ALIASES.items():
            if value.startswith(alias):
                prefix, value = scope, value[len(alias):].strip()
                break
        host = value.removesuffix('.')
        parts = host.split('.')
        if (len(host) > 253 or len(parts) < 2
                or not all(LABEL.fullmatch(p) for p in parts)
                or not re.match('[a-z]', parts[-1]) or len(parts[-1]) < 2
                or any(host == s or host.endswith('.' + s) for s in LOCAL)):
            raise ValueError(f'{FILE}:{number}: invalid public domain rule')
        if prefix and (host in SHARED or (len(parts) == 2 and len(parts[-1]) == 2
                       and parts[0] in {'ac', 'co', 'com', 'edu', 'gov', 'mil', 'net', 'org', 'or', 'ne'})):
            raise ValueError(f'{FILE}:{number}: narrow this shared suffix')
        target = role
        if role == 'ai-v2rayn':
            if prefix:
                raise ValueError(f'{FILE}:{number}: v2rayN AI exceptions require an exact host')
            if not v2rayn:
                continue
            target = 'ai'
        if hosts.setdefault(prefix + host, target) != target:
            raise ValueError(f'{FILE}:{number}: conflicting proxy roles for the same rule')
    return hosts


def load(root=ROOT, *, v2rayn=False):
    return parse((root / FILE).read_text(encoding='utf-8-sig'), v2rayn=v2rayn)


def remaining(hosts, protected):
    """Omit hosts already claimed by a service or an ad rule, including on SR."""
    if not hosts:
        return {}
    exact, suffix, patterns = set(), set(), []
    for value in protected:
        kind, _, pattern = value.partition(':')
        if kind == 'full':
            exact.add(pattern)
        elif kind == 'domain':
            suffix.add(pattern)
        elif kind in ('keyword', 'regexp'):
            patterns.append(re.compile(re.escape(pattern) if kind == 'keyword' else pattern))
    result = {}
    for rule, role in hosts.items():
        prefix, host = split(rule)
        labels = host.split('.')
        if (any('.'.join(labels[i:]) in suffix for i in range(len(labels)))
                or (not prefix and (host in exact or any(p.search(host) for p in patterns)))):
            continue
        result[rule] = role
    return result


def shadow_matches(business, ordinary):
    for section, ads_only in ((business, False), (ordinary, True)):
        for line in section.splitlines():
            parts = line.split(',', 3)
            if len(parts) < 3 or parts[0].strip().upper() not in core.DOMAIN_TYPES:
                continue
            if not ads_only or parts[2].strip().upper() in core.REJECTIONS:
                yield core.as_match(parts[0].strip(), parts[1])[1]


def ad_guards(hosts, ordinary):
    """SR keeps ads inside Johnshall. Preserve child rejections above broad overrides."""
    broad = {split(rule)[1] for rule in hosts if split(rule)[0]}
    if not broad:
        return
    for line in ordinary.splitlines():
        fields = [v.strip() for v in line.split(',', 3)]
        if len(fields) < 3 or fields[2].upper() not in core.REJECTIONS:
            continue
        kind, value = fields[0].upper(), fields[1].lower()
        if kind in ('DOMAIN', 'DOMAIN-SUFFIX'):
            labels = value.split('.')
            if (any('.'.join(labels[i:]) in broad for i in range(1, len(labels)))
                    or '+.' + value in hosts):
                yield line
        elif kind in core.DOMAIN_TYPES:
            # Non-literal ad patterns can intersect any subtree.
            yield line


def ordered(hosts):
    for rule in sorted(hosts, key=priority):
        prefix, host = split(rule)
        yield hosts[rule], KINDS[prefix], rule if prefix == '*.' else host


def shadow_block(hosts, settings, ordinary):
    if not hosts:
        return ''
    nodes = {'proxy': settings['johnshall_proxy_node_name'], 'ai': settings['openai_node_name']}
    lines = [MARKER, *ad_guards(hosts, ordinary)]
    for role, kind, value in ordered(hosts):
        modifier = '' if kind == 'DOMAIN-WILDCARD' else ',force-remote-dns'
        lines.append(f'{kind},{value},{nodes[role]}{modifier}')
    return '\n'.join(lines) + '\n\n'


def v2_rows(hosts):
    rows = []
    for role, group in groupby(ordered(hosts), key=lambda item: item[0]):
        entries = [(*core.as_match(kind, value), 'proxy') for _, kind, value in group]
        rows.extend(core.compact(entries, LABELS[role]))
    return rows


def counts(requested, active):
    return {'custom_' + role: sum(target == role for target in active.values())
            for role in LABELS} | {'custom_skipped': len(requested) - len(active)}


MUSE_SOURCES = {
    'muse_v2fly': ('https://raw.githubusercontent.com/v2fly/domain-list-community/master/data/meta-ai', 'muse.ai'),
    'muse_metacubex': ('https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/meta-ai.list', '+.muse.ai'),
}


def sync_muse(requested, fetch, previous, client):
    """Intersect live Meta AI feeds with the configured Muse scope, retaining the local fallback."""
    import hashlib
    import http.client
    import os

    records = {}
    if requested.get('+.muse.ai') != 'ai':
        return requested, records
    notes = []
    approved = {}
    for key, (url, token) in MUSE_SOURCES.items():
        try:
            raw = fetch(url, minimum=7, timeout=6)
            lines = {line.partition('#')[0].strip().lower()
                     for line in raw.decode('utf-8-sig').splitlines()}
            if token not in lines:
                raise ValueError('Muse suffix absent')
            rule = '+.' + token.removeprefix('+.')
            approved[rule] = 'ai'
            records[key] = {'url': url, 'sha256': hashlib.sha256(raw).hexdigest(),
                            'rule_count': 1, 'rules': [rule]}
            notes.append(key + ' ✓')
        except (OSError, ValueError, http.client.HTTPException) as exc:
            prior = (previous or {}).get('sources', {}).get(key)
            if prior:
                records[key] = prior
            print(f'::warning::{client} {key}: {type(exc).__name__}; keeping pinned Muse scope')
            notes.append(key + ' 未验证，保留本地规则')
    if path := os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(path, 'a', encoding='utf-8') as summary:
            summary.write(f'- {client} Muse · ' + ' · '.join(notes) + '\n')
    # Both formats describe the same suffix. Never import sibling Meta services.
    return requested | approved, records
