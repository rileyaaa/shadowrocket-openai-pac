#!/usr/bin/env python3
"""One Telegram update for both builders, preserving original review receipts.

Acknowledge reminders only after Telegram confirms acceptance.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

import notify_telegram as original
import review_queue
import ai_review_delivery
import openai_review_delivery
import routing_conflicts
import approved_dependency_review
from release_integrity import RELEASE_FILES, valid_build_report


def read_json(path: str | None) -> dict | None:
    if not path or not Path(path).is_file():
        return None
    try:
        doc = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        print(f'::warning::Unreadable report: {type(exc).__name__}')
        return None
    return doc if isinstance(doc, dict) else None


def custom_summary(report):
    stats = report.get('statistics', {})
    if any(stats.get(k) for k in ('custom_proxy', 'custom_ai', 'custom_skipped')):
        return (f"自定义域名：普通代理 {stats.get('custom_proxy', 0)}，AI {stats.get('custom_ai', 0)}，"
                f"已有规则优先 {stats.get('custom_skipped', 0)}")
    return ''


def emit_message(status: dict, shadow_ai: dict | None, v2: dict | None,
                 *, when: str, event: str, run_url: str,
                 official_docs: dict | None = None, limit=3900, compact=False) -> str:
    builds = {key: status.get(key, {}).get('exit_code') == 0
              for key in ('shadowrocket_ai', 'v2rayn')}
    publication = status.get('publish', {})
    published = publication.get('success') is True
    changed_files = publication.get('changed_files', [])
    if not isinstance(changed_files, list):
        changed_files = []
    valid = {'shadowrocket_ai': builds['shadowrocket_ai'] and valid_build_report(shadow_ai),
             'v2rayn': builds['v2rayn'] and valid_build_report(v2)}
    # Old saved reports describe only two subscriptions.
    has_dual = 'v2rayn_dual' in status or 'v2rayn_dual' in status.get('reports', {})
    if has_dual:
        dual = read_json(status.get('reports', {}).get('v2rayn_dual'))
        valid['v2rayn_dual'] = (status.get('v2rayn_dual', {}).get('exit_code') == 0
                                and valid_build_report(dual))
    has_domain = 'v2rayn_domain' in status or 'v2rayn_domain' in status.get('reports', {})
    if has_domain:
        domain = read_json(status.get('reports', {}).get('v2rayn_domain'))
        valid['v2rayn_domain'] = (status.get('v2rayn_domain', {}).get('exit_code') == 0
                                  and valid_build_report(domain))
    review_errors = any(status.get(k) for k in ('openai_review_error', 'ai_review_error', 'routing_review_error'))
    docs_error = status.get('official_docs', {}).get('exit_code', 0) != 0
    complete = all(valid.values()) and published and not review_errors
    partial = published and any(valid.values())
    overall = ('成功' if complete else '部分成功' if partial else
               '待核对' if publication.get('state') == 'pushed_unverified'
               or (published and changed_files) else '失败')
    if complete:
        advisory_warnings = []
        if docs_error:
            advisory_warnings.append('文档检查')
        if status.get('approved_dependency_review_error'):
            advisory_warnings.append('共享依赖复审')
        if advisory_warnings:
            overall = '订阅成功（' + '、'.join(advisory_warnings) + '告警）'
    lines = [f'📡 每日代理规则更新报告', f'🕚 时间：{when}（台北时间）',
             f'🔄 触发：{original.EVENTS.get(event, event)}',
             f'📦 总体状态：{overall}',
             f'📤 GitHub 发布：{status.get("publish", {}).get("state", "未执行")}', '']
    if compact:
        lines = ['📡 代理规则同步', f'时间：{when}（台北）', f'总体状态：{overall}']
        if event and event != 'schedule':
            lines.append('触发：' + original.EVENTS.get(event, event))
        lines.append('')
    sections = [('shadowrocket_ai', '🚀 Shadowrocket 小火箭（OpenAI + Gemini + Claude）', shadow_ai),
                ('v2rayn', '💻 v2rayN（OpenAI + Gemini + Claude）', v2)]
    client_names = {'shadowrocket_ai': 'Shadowrocket', 'v2rayn': 'v2rayN', 'v2rayn_dual': 'v2rayN 双节点'}
    if has_dual:
        client_names['v2rayn'] = 'v2rayN 单节点'
        sections[1] = ('v2rayn', '💻 v2rayN 单节点', v2)
        sections.append(('v2rayn_dual', '💻 v2rayN 双节点', dual))
    if has_domain:
        client_names['v2rayn_domain'] = 'v2rayN 双节点域名版'
        client_names['v2rayn_dual'] = 'v2rayN 双节点进程版'
        sections = [(k, '💻 ' + client_names[k] if k == 'v2rayn_dual' else t, r)
                    for k, t, r in sections]
        sections.append(('v2rayn_domain', '💻 ' + client_names['v2rayn_domain'], domain))
    results = []
    for key, title, report in sections:
        build = status.get(key, {})
        success = valid[key]
        output = RELEASE_FILES[key][0]
        released = output in changed_files
        if compact:
            name = client_names[key]
            uncertain = publication.get('state') == 'pushed_unverified'
            if released and (uncertain or not success):
                result = '⚠️ 推送结果待核对'
            elif not success:
                result = ('❌ 构建失败，保留旧版' if build.get('exit_code') != 0
                          else '⚠️ 构建报告不可用')
            elif not published:
                result = '❌ 构建成功，发布未确认'
            else:
                result = '✅ 已更新' if released else '✅ 无变化'
            prefix = '  ' + (name + ' ' if has_dual else '')
            results.append(f'{name}：{result}')
            if not success:
                error = str(build.get('error') or '构建报告缺失或不可信')
                lines.append(prefix + '原因：' + ' '.join(error.split())[-180:])
            if success and published and released:
                sources = report.get('changed_sources', [])
                if sources:
                    names = [original.NAMES.get(s, s) for s in sources[:3]]
                    lines.append(prefix + '来源：' + '、'.join(str(x)[:40] for x in names)
                                 + (' 等' if len(sources) > 3 else ''))
                diffs = []
                for prop, label in (('johnshall_lines', '原规则'), ('voice_prefixes', 'Voice'),
                                    ('gemini_domains', 'Gemini'), ('claude_domains', 'Claude'),
                                    ('bitbrowser_domains', 'BitBrowser')):
                    delta = report.get('stat_deltas', {}).get(prop)
                    if type(delta) is int and delta:
                        diffs.append(f'{label} {delta:+d}')
                added, removed = report.get('auto_added', []), report.get('auto_removed', [])
                if added or removed:
                    diffs.append(f'OpenAI 自动 +{len(added)}/-{len(removed)}')
                if diffs:
                    lines.append(prefix + '变化：' + '；'.join(diffs))
                if key in ('shadowrocket_ai', 'v2rayn') and custom_summary(report):
                    lines.append(prefix + custom_summary(report))
                if report.get('settings_changed'):
                    lines.append(prefix + '节点名称已更新')
            if success and report.get('review_decisions_changed'):
                lines.append(prefix + '人工审核记录已更新')
            continue
        lines += ['━━━━━━━━━━━━━━', title,
                  f'构建：{"✅ 成功" if success else "❌ 失败 / 报告不可用"}']
        if not success:
            error = str(build.get('error') or '构建报告缺失或不可信')
            lines.append('原因：' + error[-350:])
            if released and published:
                lines.append('发布：⚠️ GitHub 已确认推送此配置，但构建报告缺失；必须核对内容')
            elif released:
                lines.append('发布：⚠️ 推送结果待核对')
            elif build.get('exit_code') != 0:
                lines.append('配置：本次构建失败，保留上一次已发布版本')
            else:
                lines.append('配置：本次没有确认的订阅变更，需检查构建报告')
            continue
        if released and publication.get('state') == 'pushed_unverified':
            lines.append('发布：⚠️ 推送结果待核对')
        elif not published:
            lines.append('发布：❌ 未确认 GitHub 发布（本地构建成功）')
        else:
            lines += [f'发布：{"✅ 已更新" if released else "✅ 已检查，内容无变化"}']
        lines += [f'配置变化：{"有更新" if report.get("config_changed") else "无变化"}']
        # Both fixed-node renderings reuse the verified single-node inputs.
        source = v2 if key in ('v2rayn_dual', 'v2rayn_domain') else report
        sources = (source or {}).get('changed_sources')
        changes = '未提供' if sources is None else ', '.join(original.NAMES.get(s, s) for s in sources) or '无'
        lines.append('上游变化来源：' + changes)
        stats = report.get('statistics', {})
        if custom_summary(report):
            lines.append(custom_summary(report))
        deltas = (source or {}).get('source_count_deltas', {})
        if deltas:
            lines.append('来源规则增减：' + '；'.join(f'{original.NAMES.get(k, k)} {v:+d}' for k,v in sorted(deltas.items())))
        if key == 'shadowrocket_ai':
            if report.get('settings_changed'):
                lines.append('节点名称：已更新')
            if report.get('review_decisions_changed'):
                lines.append('人工审核记录文件已变更' + ('，分流配置无变化' if not report.get('config_changed') else ''))
            added, removed = report.get('auto_added', []), report.get('auto_removed', [])
            lines.append(f'OpenAI 自动规则新增 {len(added)} / 删除 {len(removed)}')
            for values, label in ((added, '新增'), (removed, '删除')):
                if values:
                    lines.append(label + '：' + '；'.join(str(x)[:100] for x in values[:3]) + ('…' if len(values) > 3 else ''))
            for prop, label in [('johnshall_lines', 'Johnshall 原规则'),
                                ('voice_prefixes', 'OpenAI Voice IP'),
                                ('gemini_domains', 'Gemini 审核域名'),
                                ('claude_domains', 'Claude 审核域名'),
                                ('retained_ad_rules', '广告拦截'),
                                ('conf_bytes', '订阅字节数')]:
                if type(stats.get(prop)) is int:
                    diff = report.get('stat_deltas', {}).get(prop)
                    lines.append(f'{label}：{stats[prop]}' + (f' ({diff:+d})' if type(diff) is int and diff else ''))
            review_counts = report.get('ai_review_counts', {})
            lines.append('AI 审核：待审 {pending} / 暂缓 {cooling} / 到期 {due}'.format(
                pending=review_counts.get('pending', '?'), cooling=review_counts.get('cooling', '?'),
                due=review_counts.get('due', '?')))
        else:
            for prop, label in [('routing_objects', '路由对象'), ('domain_rules', '域名规则'),
                                ('ip_rules', 'IP 规则'), ('process_rules', '进程规则'),
                                ('proxy_rules', '代理规则'), ('direct_rules', '直连规则'),
                                ('block_rules', '拦截规则'), ('json_bytes', 'JSON 字节数'),
                                ('bitbrowser_domains', 'BitBrowser 域名'),
                                ('gemini_domains', 'Gemini 审核域名'),
                                ('claude_domains', 'Claude 审核域名')]:
                if type(stats.get(prop)) is int:
                    diff = report.get('stat_deltas', {}).get(prop)
                    lines.append(f'{label}：{stats[prop]}' + (f' ({diff:+d})' if type(diff) is int and diff else ''))
            if key != 'v2rayn_domain' and stats.get('process_rules', 0) == 0:
                lines.append('⚠️ 未配置经确认的进程路径')
    if compact:
        pos = lines.index('') + 1
        lines[pos:pos] = results
    alert_start = len(lines)
    lines += (['', '🔔 需关注'] if compact else ['', '━━━━━━━━━━━━━━', '🔔 异常与人工审核'])
    alert_body = len(lines)
    if published:
        for key, report in (('shadowrocket_ai', shadow_ai), ('v2rayn', v2)):
            newly = report.get('newly_covered_patches', []) if valid[key] else []
            if newly:
                lines.append(f'{client_names[key]} 新增 {len(newly)} 条已被覆盖的补丁，可复核')
                lines.extend('· ' + rule for rule in (newly[:3] if compact else newly))
    openai = status.get('openai_review')
    if openai:
        new, due = openai['new_candidates'], openai['due_candidates']
        counts = openai['counts']
        if not compact:
            lines.append(f'OpenAI 合并审核：待审 {counts["pending"]} / 到期 {counts["due"]} / 暂缓 {counts["cooling"]}')
            lines.append(f'本次提醒：待审 {len(new)} / 复审 {len(due)}；未处理每 {openai["reminder_interval_days"]} 天')
        elif new or due:
            lines.append(f'OpenAI 审核：待审 {len(new)} / 复审 {len(due)}')
        for item in new[:2 if compact else 3]:
            lines.append('· 待审 ' + item['rule'][:120]
                         + ('' if compact else ' [' + ', '.join(item['sources'])[:100] + ']'))
        for item in due[:2 if compact else 3]:
            lines.append(f'· 复审 {item["rule"][:120]}'
                         + ('' if compact else f'（上次 {item["reviewed_at"]}；到期 {item["review_due_on"]}）'))
        if len(new) > (2 if compact else 3) or len(due) > (2 if compact else 3):
            lines.append('其余请查看本次 Actions 完整摘要。')
        if openai['stale_clients']:
            lines.append('⚠️ OpenAI 审核保留旧快照：' + ', '.join(openai['stale_clients']))
        if openai['deployment_pending']:
            lines.append(f'已批准但等待旧端更新：{len(openai["deployment_pending"])} 项')
        for warning in openai['warnings'][:2]:
            lines.append('⚠️ ' + str(warning)[:140])
    elif status.get('openai_review_error'):
        lines.append('⚠️ OpenAI 合并审核失败：' + str(status['openai_review_error'])[:140])
    else:
        if valid['shadowrocket_ai']:
            new = shadow_ai.get('new_excluded_candidates', [])
            due = shadow_ai.get('review_due_candidates', [])
            if not compact or new or due:
                lines.append(f'OpenAI 新增待审核：{len(new)}；到期复审：{len(due)}')
            for item in new[:4]:
                lines.append('· 新增 ' + str(item.get('rule', '?'))[:120] + ' [' +
                             ', '.join(item.get('sources', []))[:100] + ']')
            for item in due[:4]:
                lines.append('· 复审 ' + str(item.get('rule', '?'))[:120] +
                             f'（上次 {item.get("reviewed_at", "?")}；到期 {item.get("review_due_on", "?")}）')
            if len(new) > 4 or len(due) > 4:
                lines.append('其余审核项请查看本次 Actions 完整摘要。')
            counts = shadow_ai.get('manual_review_counts', {})
            if not compact and isinstance(counts, dict):
                lines.append(f'OpenAI 审核：待审 {counts.get("pending", "?")} / '
                             f'到期 {counts.get("due", "?")}')
                if counts.get('due'):
                    lines.append(f'未处理到期项每 {shadow_ai.get("review_reminder_interval_days", 30)} 天提醒一次。')
            for warning in shadow_ai.get('review_warnings', [])[:2]:
                lines.append('⚠️ ' + str(warning)[:140])
        else:
            lines.append('⚠️ Shadowrocket AI 审核报告缺失；不确认提醒送达状态')
    if not published:
        lines.append('⚠️ ' + str(publication.get('error', 'GitHub 未确认发布'))[:250])
    shared = status.get('ai_review')
    if shared:
        counts = shared['review_counts']
        alerts = shared['alerts']
        if not compact:
            lines.append(f'Gemini/Claude 合并审核：待审 {counts["pending"]} / 暂缓 {counts["cooling"]} / 到期 {counts["due"]}')
            lines.append(f'本次需提醒：{len(alerts)} 条（到期未处理每 {shared["reminder_interval_days"]} 天）')
        elif alerts:
            lines.append(f'Gemini/Claude 审核：{len(alerts)} 条需处理')
        for item in alerts[:2 if compact else 4]:
            suffix = (f'（上次 {item.get("reviewed_at")}；到期 {item.get("review_due_on")}）'
                      if item['status'] == 'due' else '（新增待审）')
            lines.append('· ' + item['service'] + ' ' + item['rule'][:120] + ('' if compact else suffix))
        if len(alerts) > (2 if compact else 4):
            lines.append('其余请查看本次 Actions 完整摘要。')
        if shared.get('deployment_pending'):
            lines.append(f'已审核但等待旧端更新：{len(shared["deployment_pending"])} 项')
        if shared.get('stale_clients'):
            lines.append('⚠️ 审核候选沿用上次快照：' + ', '.join(shared['stale_clients']))
    elif status.get('ai_review_error'):
        lines.append('⚠️ 合并审核队列更新失败：' + str(status['ai_review_error'])[:140])
    elif not any(valid.values()):
        lines.append('⚠️ 无有效客户端报告；AI 审核快照未刷新')
    docs_status = status.get('official_docs', {})
    if docs_status.get('exit_code', 0) != 0:
        lines.append('⚠️ 本周官方网络文档检查不可用；不影响规则更新：' +
                     str(docs_status.get('error', '未知原因'))[:140])
    elif official_docs and official_docs.get('checked') and (not compact or official_docs.get('changed')):
        lines.append('🗓 官方网络文档：' +
                     ('发现变化，待人工核实' if official_docs.get('changed')
                      else '每日检查完成，域名无变化'))
    routing = status.get('routing_review')
    if status.get('routing_review_error'):
        lines.append('⚠️ 冲突审核状态更新失败：' + str(status['routing_review_error'])[:140])
    elif routing:
        if routing['alert'] or (not compact and routing['count']):
            lines.append(f'v2rayN 前置拦截冲突：{routing["count"]} 对（不改变分流）')
        if routing['alert']:
            lines.append(f'新增 {len(routing["added"])} / 消失 {len(routing["removed"])}' +
                         ('；到期复查' if routing['due'] else ''))
            for label, items in (('新增', routing['added']), ('消失', routing['removed']),
                                 ('复查', routing['pairs'] if routing['due'] and not routing['added'] and not routing['removed'] else [])):
                for item in items[:2]:
                    lines.append('· ' + label + ' ' + item['proxy_rule'][:100] + ' ← ' + item['earlier_block_rule'][:100])
    elif valid['v2rayn'] and v2.get('routing_conflicts', {}).get('count'):
        lines.append(f'⚠️ v2rayN：{v2["routing_conflicts"]["count"]} 对前置拦截交集；完整结果见摘要。')
    dependencies = status.get('approved_dependency_review')
    if status.get('approved_dependency_review_error'):
        lines.append('⚠️ 已批准共享依赖复审清单不可用（不影响订阅）：' + str(status['approved_dependency_review_error'])[:140])
    elif dependencies:
        if not compact:
            lines.append(f'已批准共享依赖：{len(dependencies["groups"])} 组 / 待复审 {dependencies["due_count"]} 组')
        if dependencies['alerts']:
            lines.append(f'共享依赖复审：{len(dependencies["alerts"])} 组需处理' if compact else
                         f'本次复审提醒：{len(dependencies["alerts"])} 组（不自动改规则；完整范围见 Actions 摘要）')
            if not compact:
                for item in dependencies['alerts'][:2]:
                    lines.append('· ' + item['id'])
    if compact and len(lines) == alert_body:
        del lines[alert_start:]
    return fit_message(lines[:alert_start], lines[alert_start:], run_url, limit=limit)


def fit_message(details, alerts, run_url, limit=3900):
    """Keep review counts and warnings visible when the daily report is long."""
    footer = ['', '🔗 GitHub Actions：' + run_url] if run_url else []
    full = '\n'.join(details + alerts + footer)
    if limit is None or len(full) <= limit:
        return full
    omitted = '…部分详情省略，完整内容见 GitHub Actions 执行摘要。'
    # Preserve the header and every alert-category summary first. Examples
    # are already present in the full Actions summary.
    end = max([5] + [i + 1 for i, line in enumerate(details)
                     if line.startswith(('Shadowrocket：', 'v2rayN：', 'v2rayN 单节点：', 'v2rayN 双节点'))])
    header = details[:end]
    remaining = details[end:]
    alert_lines = list(alerts)
    def render(body, notices):
        return '\n'.join(header + body + [omitted] + notices + footer)
    if len(render([], alert_lines)) > limit:
        alert_lines = [line for line in alert_lines
                       if not line.startswith(('· ', '其余'))]
    if len(render([], alert_lines)) > limit:
        # Each alert line is bounded by its formatter; this final guard
        # protects the transport even against unusually long input.
        budget = limit - len(render([], [])) - 1
        alert_lines = ['\n'.join(alert_lines)[:max(0, budget)]]
    chosen = []
    for line in remaining:
        if len(render(chosen + [line], alert_lines)) > limit:
            break
        chosen.append(line)
    return render(chosen, alert_lines)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument('--status-file', required=True, type=Path)
    p.add_argument('--review-state-file', type=Path)
    p.add_argument('--ai-review-state-file', type=Path)
    p.add_argument('--conflict-state-file', type=Path)
    p.add_argument('--dependency-state-file', type=Path)
    args = p.parse_args()
    status = read_json(str(args.status_file)) or {
        'shadowrocket_ai': {'exit_code': -1, 'error': 'Build status file missing'},
        'v2rayn_domain': {'exit_code': -1, 'error': 'Build status file missing'},
        'v2rayn_dual': {'exit_code': -1, 'error': 'Build status file missing'},
        'v2rayn': {'exit_code': -1, 'error': 'Build status file missing'},
        'publish': {'success': False, 'state': 'not-run'}}
    v2 = read_json(status.get('reports', {}).get('v2rayn'))
    shadow_ai = read_json(status.get('reports', {}).get('shadowrocket_ai'))
    official_docs = read_json(status.get('reports', {}).get('official_docs'))
    if status.get('official_docs', {}).get('exit_code', 0) != 0:
        official_docs = None  # Unverified advisory data must not look published.
    repo = os.environ.get('GITHUB_REPOSITORY', '')
    run_id = os.environ.get('GITHUB_RUN_ID', '')
    run_url = (f'{os.environ.get("GITHUB_SERVER_URL", "https://github.com")}/'
               f'{repo}/actions/runs/{run_id}') if repo and run_id else ''
    now = datetime.now(ZoneInfo('Asia/Taipei')).strftime('%Y-%m-%d %H:%M:%S')
    report_context = {'when': now, 'event': os.environ.get('GITHUB_EVENT_NAME', ''),
                      'run_url': run_url, 'official_docs': official_docs}
    message = emit_message(status, shadow_ai, v2, compact=True, **report_context)
    print(message)
    summary_path = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary_path:
        with open(summary_path, 'a', encoding='utf-8') as f:
            # Telegram length limits must never truncate the Actions summary.
            full_message = emit_message(status, shadow_ai, v2, limit=None, **report_context)
            f.write('## Shadowrocket + v2rayN 真实构建及发布报告\n\n~~~text\n'
                    + full_message + '\n~~~\n')
            if status.get('openai_review'):
                f.write('\n### OpenAI 合并审核清单\n\n')
                for item in status['openai_review']['entries']:
                    f.write(f'- {item["rule"]} — {item["status"]}；上次 {item.get("reviewed_at")}；到期 {item.get("review_due_on")}；原因 {item.get("reason", "—")}；{item["client_coverage"]}\n')
            elif status.get('shadowrocket_ai', {}).get('exit_code') == 0 and valid_build_report(shadow_ai):
                for key in ('new_excluded_candidates', 'review_due_candidates'):
                    if shadow_ai.get(key):
                        f.write(f'\n### OpenAI {key}\n\n')
                        for item in shadow_ai[key]:
                            f.write('- ' + str(item.get('rule', '?')) + ' — ' +
                                     ', '.join(item.get('sources', [])) + '\n')
                            if key == 'review_due_candidates':
                                f.write(f'  上次审核：{item.get("reviewed_at")}；到期：{item.get("review_due_on")}；'
                                        f'此前原因：{item.get("reason")}\n')
            if official_docs and official_docs.get('changes'):
                f.write('\n### 每日官方文件变化（未自动批准）\n\n')
                for change in official_docs['changes']:
                    f.write(f'- {change["service"]}: +{len(change["added"])} / -{len(change["removed"])} 主机；'
                            f'未分类 +{len(change.get("other_added", []))} / -{len(change.get("other_removed", []))}\n')
                    for client, hosts in change.get('uncovered_by_client', {}).items():
                        f.write(f'  - {client} 未完整覆盖：{len(hosts)} 项（仅供人工审核）\n')
                        for host in hosts:
                            f.write(f'    - {host}\n')
                    for key in ('added', 'removed', 'other_added', 'other_removed'):
                        for host in change.get(key, []):
                            f.write(f'  - {key}: {host}\n')
            if status.get('ai_review'):
                f.write('\n### Gemini / Claude 合并审核清单\n\n')
                for item in status['ai_review']['review_candidates']:
                    f.write(f'- {item["service"]}: {item["rule"]} ({", ".join(item["sources"])}) '
                            f'— {item["status"]}；上次 {item.get("reviewed_at")}；到期 {item.get("review_due_on")}\n')
            if status.get('approved_dependency_review'):
                f.write('\n### 已批准共享依赖复审（仅提醒，不自动调整）\n\n')
                for item in status['approved_dependency_review']['groups']:
                    f.write(f'- {item["id"]} / {item["scope"]}：{item["status"]}；'
                            f'上次 {item["reviewed_at"] or "待核实"}；到期 {item["due_on"] or "待首次复核"}\n'
                            f'  - 规则：{", ".join(item["rules"])}\n'
                            f'  - 依据：{item["evidence"]}\n  - 复审重点：{item["note"]}\n')
            if status.get('v2rayn', {}).get('exit_code') == 0 and valid_build_report(v2):
                # Prefer the verified conflict observation. An invalid raw
                # report must not prevent the combined alert from being sent.
                conflicts = status.get('routing_review')
                if conflicts is None and not status.get('routing_review_error'):
                    conflicts = v2.get('routing_conflicts')
                if isinstance(conflicts, dict) and conflicts.get('count'):
                    f.write('\n### v2rayN 前置拦截冲突（仅报告，未改变路由）\n\n')
                    for item in conflicts.get('pairs', conflicts.get('examples', [])):
                        f.write(f'- {item["proxy_rule"]} ← {item["earlier_block_rule"]}\n')
                    f.write('\n' + conflicts['limitations'] + '\n')
                for warning in v2.get('warnings', []):
                    f.write('\n- ⚠️ ' + str(warning) + '\n')
    token, chat_id = (os.environ.get('TELEGRAM_BOT_TOKEN', '').strip(),
                      os.environ.get('TELEGRAM_CHAT_ID', '').strip())
    if not token or not chat_id:
        print('::error::Missing Telegram secrets; report not sent and receipt not acknowledged')
        return 1
    try:
        original.send(token, chat_id, message)
    except original.DeliveryUnknown:
        print('::error::Telegram delivery unknown; not resending this run; receipts unchanged')
        return 1
    except (OSError, RuntimeError, ValueError) as exc:
        print(f'::error::Telegram delivery failed: {type(exc).__name__}; receipts unchanged')
        return 1
    print('Unified Telegram report sent.')
    receipt_files = []
    if (args.review_state_file and status.get('openai_review')
            and status.get('publish', {}).get('success') is True and run_url and summary_path):
        try:
            review_queue.acknowledge(openai_review_delivery.receipt_report(status['openai_review']), args.review_state_file)
            receipt_files.append(str(args.review_state_file))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            print(f'::error::OpenAI review receipt acknowledgement failed: {type(exc).__name__}')
            return 1
    elif (not status.get('openai_review_error') and args.review_state_file and valid_build_report(shadow_ai)
            and status.get('shadowrocket_ai', {}).get('exit_code') == 0
            and status.get('publish', {}).get('success')
            and run_url and summary_path):
        try:
            review_queue.acknowledge(shadow_ai, args.review_state_file)
            receipt_files.append(str(args.review_state_file))
        except (OSError, ValueError, TypeError) as exc:
            print(f'::error::Telegram delivered, but review acknowledgement failed: {type(exc).__name__}')
            return 1
    if (args.ai_review_state_file and status.get('ai_review')
            and status.get('publish', {}).get('success') is True
            and run_url and summary_path):
        try:
            ai_review_delivery.acknowledge(status['ai_review'], args.ai_review_state_file)
            receipt_files.append(str(args.ai_review_state_file))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            print(f'::error::AI review receipt acknowledgement failed: {type(exc).__name__}')
            return 1
    if (args.conflict_state_file and status.get('routing_review', {}).get('alert')
            and status.get('publish', {}).get('success') is True and run_url and summary_path):
        try:
            routing_conflicts.acknowledge(status['routing_review'], args.conflict_state_file)
            receipt_files.append(str(args.conflict_state_file))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            print(f'::error::Conflict receipt acknowledgement failed: {type(exc).__name__}')
            return 1
    if (args.dependency_state_file and status.get('approved_dependency_review', {}).get('alerts')
            and status.get('publish', {}).get('success') is True and run_url and summary_path):
        try:
            approved_dependency_review.acknowledge(status['approved_dependency_review'], args.dependency_state_file)
            receipt_files.append(str(args.dependency_state_file))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            print(f'::error::Approved dependency receipt failed: {type(exc).__name__}')
            return 1
    # Stage only receipts explicitly acknowledged in this run.
    if args.status_file.is_file():
        status['receipt_files'] = receipt_files
        review_queue.write_json(args.status_file, status)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
