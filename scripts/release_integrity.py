"""Build-input provenance and fail-closed release validation."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SHADOW_AI_FILES = ('Shadowrocket_Johnshall_AI.conf',
                   'data/ai-shadowrocket-sources.json',
                   'rules/johnshall-apple-news.list', 'rules/openai-auto.list',
                   'data/sources.json')
V2_FILES = ('v2rayN_Johnshall_AI.json', 'data/v2rayn-sources.json')
DUAL_FILES = ('v2rayN_Johnshall_AI_Dual.json',)
DOMAIN_FILES = ('v2rayN_Johnshall_AI_Dual_Domain.json',)
FIXED_VARIANTS = {'v2rayn_dual': DUAL_FILES, 'v2rayn_domain': DOMAIN_FILES}
RELEASE_FILES = {'shadowrocket_ai': SHADOW_AI_FILES, 'v2rayn': V2_FILES, **FIXED_VARIANTS}
COMMON_INPUTS = ('scripts/custom_routes.py', 'config/custom-proxy.rules',
                 'scripts/build.py', 'scripts/v2rayn_core.py',
                 'scripts/ai_services.py', 'scripts/release_integrity.py',
                 'scripts/upstream_integrity.py', 'scripts/route_semantics.py',
                 'scripts/review_queue.py', 'config/review-decisions.json',
                 'config/manual-openai.rules', 'config/ai-services.rules',
                 'config/ai-review-decisions.json')
CLIENT_INPUTS = {
    **{key: ('scripts/build_v2rayn_dual.py', 'config/user-settings.json') for key in FIXED_VARIANTS},
    'shadowrocket_ai': ('scripts/build_ai_shadowrocket.py', 'scripts/build_v2rayn.py',
                        'config/user-settings.json',
                        'config/reviewed-johnshall-ad-decrease.json',
                        'config/reviewed-voice-expansion.json'),
    'v2rayn': ('scripts/build_v2rayn.py', 'scripts/routing_conflicts.py',
               'config/reviewed-johnshall-ad-decrease.json', 'config/reviewed-voice-expansion.json', 'config/v2rayn/openai-extra.rules',
               'config/v2rayn/verified-processes.txt', 'data/bitbrowser_domains.txt'),
}

def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def artifact_manifest(paths, root: Path = ROOT) -> dict:
    return {path: digest(root / path) for path in paths}

def build_inputs_fingerprint(client: str, root: Path = ROOT) -> str:
    paths = COMMON_INPUTS + CLIENT_INPUTS[client]
    inputs = {p: digest(root / p) if (root / p).is_file() else None for p in paths}
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()

def fixed_stats(source_stats, rows, size, domain_only):
    stats = {**source_stats, 'json_bytes': size}
    if domain_only:
        processes = [r for r in rows if 'process' in r]
        count = sum(len(r['process']) for r in processes)
        if not count or count != stats['process_rules']:
            raise ValueError('Process count differs from verified v2rayN report')
        stats['routing_objects'] -= len(processes)
        stats['proxy_rules'] -= count
        stats['process_rules'] = 0
    return stats


def valid_build_report(report) -> bool:
    return (isinstance(report, dict)
            and report.get('build_success') is True
            and type(report.get('config_changed')) is bool
            and isinstance(report.get('statistics'), dict)
            and bool(report['statistics']))

def validate_release(client: str, status: dict, root: Path = ROOT) -> dict:
    """A successful exit alone cannot authorize staging."""
    path = status.get('reports', {}).get(client)
    if not isinstance(path, str) or not Path(path).is_file():
        raise ValueError('Missing fresh build report')
    report = json.loads(Path(path).read_text(encoding='utf-8'))
    if not valid_build_report(report):
        raise ValueError('Incomplete or unsuccessful build report')
    expected = RELEASE_FILES[client]
    manifest = report.get('artifact_sha256')
    if not isinstance(manifest, dict) or set(manifest) != set(expected):
        raise ValueError('Missing or unexpected artifact manifest paths')
    for name in expected:
        if not isinstance(manifest[name], str) or not re.fullmatch(r'[0-9a-f]{64}', manifest[name]):
            raise ValueError('Invalid artifact digest: ' + name)
        if digest(root / name) != manifest[name]:
            raise ValueError('Artifact digest mismatch: ' + name)
    if client in FIXED_VARIANTS:
        from build_v2rayn_dual import node_names
        from route_semantics import verify_dual
        if status.get('v2rayn', {}).get('exit_code') != 0:
            raise ValueError('Shared v2rayN build failed')
        source = validate_release('v2rayn', status, root)
        output = root / expected[0]
        rows = json.loads((root / V2_FILES[0]).read_bytes())
        domain_only = client == 'v2rayn_domain'
        stats = fixed_stats(source['statistics'], rows, output.stat().st_size, domain_only)
        if (report.get('source_manifest') != source['artifact_sha256']
                or report.get('build_inputs_sha256') != build_inputs_fingerprint(client, root)
                or report['statistics'] != stats):
            raise ValueError('Dual report does not match validated source or settings')
        verify_dual(rows, json.loads(output.read_bytes()), node_names(root), domain_only=domain_only)
        return report
    output, state_path = expected[:2]
    state = json.loads((root / state_path).read_text(encoding='utf-8'))
    if not isinstance(state, dict) or state.get('schema_version') != 2:
        raise ValueError('Invalid generated release state')
    if state.get('output_sha256') != manifest[output]:
        raise ValueError('Output/state digest mismatch')
    if state.get('build_inputs_sha256') != build_inputs_fingerprint(client, root):
        raise ValueError('Generated release does not match current build inputs')
    if not isinstance(state.get('statistics'), dict) or not state['statistics']:
        raise ValueError('Missing generated release statistics')
    for key, value in state['statistics'].items():
        if report['statistics'].get(key) != value:
            raise ValueError('Report/state statistics mismatch: ' + key)
    size_key = 'conf_bytes' if client == 'shadowrocket_ai' else 'json_bytes'
    if report['statistics'].get(size_key) != (root / output).stat().st_size:
        raise ValueError('Report/output byte count mismatch')
    if client == 'shadowrocket_ai':
        for key, name in (('voice_auto_sha256', 'rules/openai-auto.list'),
                          ('legacy_state_sha256', 'data/sources.json')):
            if state.get(key) != manifest[name]:
                raise ValueError('Auxiliary state digest mismatch: ' + name)
        # The manifest binds staged bytes, but is itself generated from those
        # same files. Independently bind the raw ruleset to both source records.
        from build import RULESET_SOURCES
        legacy_state = json.loads((root / 'data/sources.json').read_text(encoding='utf-8'))
        for key, (_, name) in RULESET_SOURCES.items():
            for metadata in (state, legacy_state):
                sources = metadata.get('sources') if isinstance(metadata, dict) else None
                record = sources.get(key) if isinstance(sources, dict) else None
                if not isinstance(record, dict) or record.get('sha256') != manifest[name]:
                    raise ValueError('Ruleset/source digest mismatch: ' + name)
    from route_semantics import verify_release_routes
    verify_release_routes(client, root, state, report)
    return report
