#!/usr/bin/env python3
"""Run two independent upstream builds and two offline dual-node renderings."""
from __future__ import annotations
import argparse
import json
import os
import signal
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid


DIAGNOSTIC_TAIL_BYTES = 12_000
READ_BYTES = 16_384


def drain_tail(stream, tail: bytearray, reader_errors: list) -> None:
    """Read both pipes continuously without retaining their full contents."""
    try:
        with stream:
            while chunk := stream.read1(READ_BYTES):
                tail.extend(chunk)
                del tail[:-DIAGNOSTIC_TAIL_BYTES]
    except OSError as exc:
        reader_errors.append(type(exc).__name__)


def stop_process_tree(proc) -> None:
    # Actions is POSIX; a child's descendants may still hold its pipes.
    try:
        if os.name == 'posix':
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except ProcessLookupError:
        pass


def execute(label: str, command: list[str], *, regression: bool = False, timeout: float = 200) -> dict:
    print(f'::group::{label}', flush=True)
    try:
        deadline = time.monotonic() + timeout
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=(os.name == 'posix'))
        tails = [bytearray(), bytearray()]
        reader_errors = []
        readers = [threading.Thread(target=drain_tail, args=(pipe, tail, reader_errors), daemon=True)
                   for pipe, tail in zip((proc.stdout, proc.stderr), tails)]
        for reader in readers:
            reader.start()
        complete = False
        try:
            proc.wait(timeout=max(0, deadline - time.monotonic()))
            for reader in readers:
                reader.join(timeout=max(0, deadline - time.monotonic()))
            complete = not any(reader.is_alive() for reader in readers)
        except subprocess.TimeoutExpired:
            pass
        finally:
            if not complete:
                stop_process_tree(proc)
                proc.wait(timeout=2)
                for reader in readers:
                    reader.join(timeout=.1)
        if not complete:
            return {'exit_code': 124, 'error': f'{label} timed out after {timeout}s'}
        if reader_errors:
            return {'exit_code': 125, 'error': 'Cannot collect child diagnostics: ' + ', '.join(reader_errors)}
        # Diagnostic output may include upstream text. Never interpret it as
        # Actions workflow commands; preserve marker ordering in one stream.
        stdout, stderr = [tail.decode('utf-8', 'replace') for tail in tails]
        token = uuid.uuid4().hex
        print(f'::stop-commands::{token}', flush=True)
        try:
            print(stdout, flush=True)
            print(stderr, flush=True)
        finally:
            print(f'::{token}::', flush=True)
        if regression:
            if proc.returncode:
                print(f'::error::{label} failed (exit code {proc.returncode})', flush=True)
            else:
                print(f'{label}: passed', flush=True)
        return {'exit_code': proc.returncode,
                'error': stderr.strip()[-1500:] if proc.returncode else ''}
    except subprocess.TimeoutExpired:
        return {'exit_code': 124, 'error': f'{label} timed out and did not stop promptly'}
    except OSError as exc:
        return {'exit_code': 127, 'error': f'{type(exc).__name__}: {exc}'}
    finally:
        print('::endgroup::', flush=True)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument('--work-dir', required=True, type=Path)
    args = p.parse_args()
    args.work_dir.mkdir(parents=True, exist_ok=True)
    v2_report = args.work_dir / 'v2rayn-report.json'
    domain_report = args.work_dir / 'v2rayn-domain-report.json'
    dual_report = args.work_dir / 'v2rayn-dual-report.json'
    ai_report = args.work_dir / 'shadowrocket-ai-report.json'
    docs_report = args.work_dir / 'ai-docs-audit-report.json'
    status_path = args.work_dir / 'dual-status.json'
    for path in (v2_report, dual_report, domain_report, ai_report, docs_report, status_path):
        path.unlink(missing_ok=True)
    # Even a stale-base retry fits inside the job budget: at most 4 × 90s + 2 × 30s for variant tests
    # plus 2 × 180s for builds, 2 × 30s for rendering and 60s for the optional docs check.
    tests = {}
    status = {'tests': tests, 'reports': {'shadowrocket_ai': str(ai_report),
              'v2rayn': str(v2_report), 'v2rayn_dual': str(dual_report),
              'v2rayn_domain': str(domain_report), 'official_docs': str(docs_report)},
              'publish': {'success': False, 'state': 'pending'}}
    for key in ('shadowrocket_ai', 'v2rayn', 'v2rayn_dual', 'v2rayn_domain', 'official_docs'):
        status[key] = {'exit_code': 125, 'error': 'Not completed in this run'}

    def checkpoint():
        tmp = status_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(status, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        tmp.replace(status_path)

    def regression(group):
        tests[group] = execute('Offline regression: ' + group,
                               [sys.executable, '-B', 'scripts/test_groups.py', group],
                               regression=True, timeout=30 if group in ('v2rayn_dual', 'v2rayn_domain') else 90)
        checkpoint()

    checkpoint()
    regression('shared')
    for key, group, script, report in (
        ('shadowrocket_ai', 'shadowrocket', 'build_ai_shadowrocket.py', ai_report),
        ('v2rayn', 'v2rayn', 'build_v2rayn.py', v2_report),
    ):
        regression(group)
        failure = next((tests[name] for name in ('shared', group) if tests[name]['exit_code']), None)
        if failure:
            status[key] = {'exit_code': failure['exit_code'],
                           'error': 'Relevant offline regression failed: ' + failure['error']}
        else:
            status[key] = execute('Independent build: ' + key,
                                  [sys.executable, 'scripts/' + script, '--report-file', str(report)], timeout=180)
        checkpoint()
    for key, label, report, flags in (
        ('v2rayn_dual', 'Offline dual rendering', dual_report, []),
        ('v2rayn_domain', 'Offline domain rendering', domain_report, ['--domain-only']),
    ):
        regression(key)
        if status['v2rayn']['exit_code']:
            status[key] = {'exit_code': 1, 'error': 'Shared v2rayN build failed'}
        elif tests[key]['exit_code']:
            status[key] = tests[key]
        else:
            status[key] = execute(label,
                [sys.executable, 'scripts/build_v2rayn_dual.py', '--source-report', str(v2_report),
                 '--report-file', str(report), *flags], timeout=30)
        checkpoint()
    regression('docs')
    if tests['docs']['exit_code']:
        status['official_docs'] = {'exit_code': tests['docs']['exit_code'],
                                   'error': 'Official documentation regression failed: ' + tests['docs']['error']}
    else:
        status['official_docs'] = execute('Weekly official Gemini / Claude doc advisory',
            [sys.executable, 'scripts/audit_ai_docs.py', '--report-file', str(docs_report),
             '--shadow-report', str(ai_report), '--v2-report', str(v2_report)], timeout=60)
    checkpoint()
    print(f'Build status: Shadowrocket AI={status["shadowrocket_ai"]["exit_code"]}, '
          f'v2rayN={status["v2rayn"]["exit_code"]}, dual={status["v2rayn_dual"]["exit_code"]}, domain={status["v2rayn_domain"]["exit_code"]}; saved {status_path}')
    return 0  # Publish & notification still run; final checker propagates failures.


if __name__ == '__main__':
    raise SystemExit(main())
