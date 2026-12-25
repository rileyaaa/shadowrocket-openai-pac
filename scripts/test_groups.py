"""Run every discovered regression in its dependency group."""
from __future__ import annotations
import argparse
import unittest

GROUPS = ('shared', 'shadowrocket', 'v2rayn', 'v2rayn_dual', 'v2rayn_domain', 'docs')
SHADOW_MODULES = {'test_hardening', 'test_sync_reporting', 'test_ai_shadowrocket'}
# The legacy build module contains both shared parsers and Shadowrocket-only
# rendering. Keep client-specific rendering tests isolated.
SHADOW_BUILD_TESTS = {
    'test_only_johnshall_policy_field_is_replaced',
    'test_independent_layers_with_internal_dedup_only',
    'test_manual_coverage_invariant_and_two_sources',
    'test_only_two_user_variables', 'test_node_names_can_change_without_changing_tests',
    'test_exact_node_name_and_dns_escaping', 'test_settings_fail_closed',
    'test_build_uses_nodes_directly_no_groups', 'test_shadow_final_validation',
}
# Mixed modules (e.g. test_build/test_hardening) must stay fail-closed:
# if imports fail, they cannot attest to their shared contracts.
IMPORT_OWNERS = {'test_v2rayn_domain': 'v2rayn_domain',
                 'test_v2rayn_dual': 'v2rayn_dual', 'test_ai_docs': 'docs', 'test_ai_shadowrocket': 'shadowrocket',
                 'test_routing_conflicts': 'v2rayn', 'test_v2rayn': 'v2rayn'}


def group_for(test_id: str) -> str:
    parts = test_id.split('.')
    module, name = parts[0], parts[-1]
    if '_FailedTest' in parts:
        return IMPORT_OWNERS.get(name, 'shared')
    # The transport is shared but each client still makes its own requests.
    # A regression in its contract affects both builds.
    if module == 'test_hardening' and 'DownloadCompletenessTests' in parts:
        return 'shared'
    if module == 'test_build':
        return 'shadowrocket' if name in SHADOW_BUILD_TESTS else 'shared'
    if module == 'test_sync_reporting' and name.startswith(
            ('test_upstream_download', 'test_upstream_truncated', 'test_telegram',
             'test_excluded_rules')):
        return 'shared'
    if module == 'test_release_remediation' and name == 'test_v2_downloader_rejects_http200_content_range':
        return 'shared'
    if module in SHADOW_MODULES:
        return 'shadowrocket'
    if module == 'test_ai_docs':
        return 'docs'
    if module == 'test_routing_conflicts':
        return 'v2rayn'
    if module == 'test_v2rayn_domain':
        return 'v2rayn_domain'
    if module == 'test_v2rayn_dual':
        return 'v2rayn_dual'
    if module == 'test_v2rayn':
        return 'v2rayn'
    if module == 'test_release_remediation':
        if name.startswith('test_shadow'):
            return 'shadowrocket'
        if name.startswith(('test_v2_', 'test_only_approved_bitbrowser', 'test_unverified_process')):
            return 'v2rayn'
    return 'shared'

def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('group', choices=GROUPS)
    args = p.parse_args()
    tests = [test for test in flatten(unittest.defaultTestLoader.discover('tests'))
             if group_for(test.id()) == args.group]
    if not tests:
        print('No tests discovered for group: ' + args.group)
        return 1
    return 0 if unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(tests)).wasSuccessful() else 1

if __name__ == '__main__':
    raise SystemExit(main())
