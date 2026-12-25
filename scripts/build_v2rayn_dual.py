"""Offline final rendering step for the current verified v2rayN build."""
import argparse
import hashlib
import json
from pathlib import Path
import unicodedata
import sys

from build_v2rayn import atomically_write
import release_integrity as release
from route_semantics import verify_dual
from v2rayn_core import json_bytes


def node_names(root):
    settings = json.loads((root / 'config/user-settings.json').read_text(encoding='utf-8-sig'))
    names = []
    for key in ('v2rayn_ai_node_name', 'v2rayn_proxy_node_name'):
        value = settings.get(key) if isinstance(settings, dict) else None
        if (not isinstance(value, str) or not value or value != value.strip()
                or value.casefold() in {'proxy', 'direct', 'block'}
                or value.casefold().startswith('remark:') or '://' in value
                or any(unicodedata.category(c) in ('Cc', 'Cs', 'Zl', 'Zp') for c in value)):
            raise ValueError('Invalid or missing v2rayN node remark: ' + key)
        names.append(value)
    if names[0].casefold() == names[1].casefold():
        raise ValueError('v2rayN node remarks must be distinct')
    return tuple(names)


def bind(rows, names, *, domain_only=False):
    ai, ordinary = names
    policies = {layer: ai for layer in (
        'BitBrowser verified process', 'BitBrowser selected domains',
        'OpenAI official Voice IPs', 'OpenAI reviewed and user extras',
        'Gemini approved rules', 'Claude approved rules')}
    policies['Johnshall original order'] = ordinary
    policies['Custom ordinary'] = ordinary
    policies['Custom AI'] = ai
    result = []
    for row in rows:
        if row['outboundTag'] == 'proxy':
            layer = row['remarks'].partition(' / ')[0]
            if domain_only and layer == 'BitBrowser verified process':
                continue
            if layer not in policies:
                raise ValueError('Unclassified v2rayN proxy layer')
            row = {**row, 'outboundTag': policies[layer]}
        result.append(row)
    return result


def render(source_report, report_file, root=release.ROOT, *, domain_only=False):
    client = 'v2rayn_domain' if domain_only else 'v2rayn_dual'
    source = release.validate_release('v2rayn', {'reports': {'v2rayn': str(source_report)}}, root)
    names = node_names(root)
    rows = json.loads((root / release.V2_FILES[0]).read_bytes())
    output = json_bytes(bind(rows, names, domain_only=domain_only))
    if len(output) > 13_000_000:
        raise ValueError('Oversized dual routing output')
    verify_dual(rows, json.loads(output), names, domain_only=domain_only)
    name, = release.FIXED_VARIANTS[client]
    target = root / name
    report = dict(build_success=True, config_changed=not target.exists() or target.read_bytes() != output,
                  statistics=release.fixed_stats(source['statistics'], rows, len(output), domain_only),
                  source_manifest=source['artifact_sha256'],
                  build_inputs_sha256=release.build_inputs_fingerprint(client, root),
                  artifact_sha256={name: hashlib.sha256(output).hexdigest()})
    atomically_write(target, output)
    atomically_write(report_file, json_bytes(report))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-report', type=Path, required=True)
    parser.add_argument('--report-file', type=Path, required=True)
    parser.add_argument('--domain-only', action='store_true', help='Omit only the BitBrowser process override')
    args = parser.parse_args()
    try:
        render(args.source_report, args.report_file, domain_only=args.domain_only)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f'Dual rendering blocked: {exc}', file=sys.stderr)
        raise SystemExit(1)
