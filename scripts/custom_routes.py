"""User-selected exact hosts, separate from upstream review permissions."""
from pathlib import Path
import re

import v2rayn_core as core

FILE = 'config/custom-proxy.rules'
ROOT = Path(__file__).resolve().parents[1]
LABELS = {'proxy': 'Custom ordinary', 'ai': 'Custom AI'}
MARKER = '# User-selected exact proxy hosts'
LOCAL = ('localhost', 'localdomain', 'local', 'lan', 'internal', 'home.arpa', 'home', 'in-addr.arpa', 'ip6.arpa')
LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')


def parse(text):
    role = 'proxy'
    hosts = {}
    for number, line in enumerate(text.splitlines(), 1):
        value = line.partition('#')[0].strip()
        if not value.isascii():
            raise ValueError(f'{FILE}:{number}: use ASCII or Punycode')
        value = value.lower()
        if not value:
            continue
        if value in ('[proxy]', '[ai]'):
            role = value[1:-1]
            continue
        host = value.removesuffix('.')
        parts = host.split('.')
        if (len(host) > 253 or len(parts) < 2
                or not all(LABEL.fullmatch(p) for p in parts)
                or not re.match('[a-z]', parts[-1]) or len(parts[-1]) < 2
                or any(host == s or host.endswith('.' + s) for s in LOCAL)):
            raise ValueError(f'{FILE}:{number}: expected an exact public hostname')
        if hosts.setdefault(host, role) != role:
            raise ValueError(f'{FILE}:{number}: conflicting proxy roles for the same host')
    return hosts


def load(root=ROOT):
    return parse((root / FILE).read_text(encoding='utf-8-sig'))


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
    for host, role in hosts.items():
        labels = host.split('.')
        if (host in exact or any('.'.join(labels[i:]) in suffix for i in range(len(labels)))
                or any(p.search(host) for p in patterns)):
            continue
        result[host] = role
    return result


def shadow_matches(business, ordinary):
    for section, ads_only in ((business, False), (ordinary, True)):
        for line in section.splitlines():
            parts = line.split(',', 3)
            if len(parts) < 3 or parts[0].strip().upper() not in core.DOMAIN_TYPES:
                continue
            if not ads_only or parts[2].strip().upper() in core.REJECTIONS:
                yield core.as_match(parts[0].strip(), parts[1])[1]


def shadow_block(hosts, settings):
    if not hosts:
        return ''
    nodes = {'proxy': settings['johnshall_proxy_node_name'], 'ai': settings['openai_node_name']}
    return MARKER + '\n' + ''.join(
        f'DOMAIN,{host},{nodes[role]},force-remote-dns\n' for host, role in hosts.items()) + '\n'


def v2_rows(hosts):
    rows = []
    for role, label in LABELS.items():
        entries = [('domain', 'full:' + h, 'proxy') for h, target in hosts.items() if target == role]
        rows.extend(core.compact(entries, label))
    return rows


def counts(requested, active):
    return {'custom_' + role: sum(target == role for target in active.values())
            for role in LABELS} | {'custom_skipped': len(requested) - len(active)}
