# Gemini / Claude 上游待审核及到期复审

候选未自动放行。拒绝决策写入 `config/ai-review-decisions.json`，默认六个月复审；到期仅提醒，不自动批准。

| 服务 | 候选规则 | 来源 | 状态 | 上次审核 | 到期复审 |
|---|---|---|---|---|---|
| claude | `DOMAIN-SUFFIX,ant.dev` | claude_metacubex, claude_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| claude | `DOMAIN-SUFFIX,anthropic.team` | claude_metacubex, claude_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| claude | `DOMAIN-SUFFIX,antspace.dev` | claude_metacubex, claude_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| claude | `DOMAIN-SUFFIX,chatbotclaude.com` | claude_metacubex, claude_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| claude | `DOMAIN-SUFFIX,claudeacademy.com` | claude_metacubex, claude_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| claude | `DOMAIN-SUFFIX,claudemcpclient.com` | claude_metacubex, claude_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| claude | `DOMAIN-SUFFIX,claudepages.dev` | claude_metacubex, claude_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| claude | `DOMAIN-SUFFIX,claudestudio.com` | claude_metacubex, claude_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| gemini | `DOMAIN,geller-pa.googleapis.com` | gemini_metacubex, gemini_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| gemini | `DOMAIN,proactivebackend-pa.googleapis.com` | gemini_metacubex, gemini_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| gemini | `DOMAIN-SUFFIX,ai.dev` | gemini_metacubex, gemini_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| gemini | `DOMAIN-SUFFIX,antigravity.google.com` | gemini_metacubex, gemini_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| gemini | `DOMAIN-SUFFIX,g.ai` | gemini_metacubex, gemini_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |
| gemini | `DOMAIN-SUFFIX,gemma.ai` | gemini_metacubex, gemini_v2fly | 已拒绝，复审未到期 | 2026-12-25 | 2027-06-25 |

> 本次未刷新：shadowrocket_ai；保留其上次有效候选（如有）。
