# 订阅维护指南

[选择订阅与导入](../README.md) · [客户端验收](ai-egress-validation.md) · [运行记录](https://github.com/rileyaaa/shadowrocket-openai-pac/actions/workflows/sync-upstream.yml)

## 什么时候运行 Actions

| 要做的事 | 操作 |
|---|---|
| 日常同步 | [唯一工作流](../.github/workflows/sync-upstream.yml) 每天台北时间 11:00 计划运行，实际开始时间可能延后 |
| 改节点或自定义域名 | 修改 [节点备注](../config/user-settings.json) 或 [域名清单](../config/custom-proxy.rules)，提交到 `main` 自动触发 |
| 立即检查上游 | 在 Actions 选择同步工作流，点击 Run workflow，分支选 `main`，审核字段留空 |
| 上游暂时不可用 | 查看 Summary 中各版本的失败原因。来源恢复后重新运行，勿为通过校验手改基线 |
| 只改文档 | README 和 docs 不触发发布 |

推送触发范围包括 `scripts/**`、`config/**`、`tests/**`、`data/bitbrowser_domains.txt` 和工作流本身。发布后客户端仍需刷新配置或重新导入路由。

## 每日同步范围

每日任务重新拉取 Johnshall、Apple News、OpenAI（含 Voice）、Gemini、Claude 和 Muse 路由源，同时核对 Gemini 与 Claude 官方网络文档。文档变化只供审核。双节点版复用当天的 v2rayN 单节点结果。

Muse 使用 [V2Fly](https://github.com/v2fly/domain-list-community/blob/master/data/meta-ai) 和 [MetaCubeX](https://github.com/MetaCubeX/meta-rules-dat/blob/meta/geo/geosite/meta-ai.list) 的 Meta AI 清单，只接受与 `[ai]` 下 `+.muse.ai` 相符的整行。两个客户端分别记录来源摘要。源不可用或移除该项时，Actions 提示并保留本地规则。删除该配置行即可停用 Muse 同步。电脑端的 `hatch.metaaivm.com` 为单独的精确规则，可独立停用。其他 Meta 产品不随清单扩展。

## 日常只维护差异

上游照常每天更新。两个客户端共享解析和合并逻辑，各自下载、校验和保留上次成功版本。审核通过的 AI 规则先参与合并，再按需补充手工条目。

- 只合并同一服务、同一优先级和同一出口的规则。后缀覆盖根域和子域，精确主机只覆盖自身。不会把多个主机推断成整站。普通代理、直连、广告及进程规则保持原有顺序。
- 上游已能完整覆盖的补丁不再重复输出。首次发现时，合并通知按客户端提示。两份来源记录的 `covered_patches` 保存当前清单。确认所有适用客户端都已覆盖，再删除对应补丁。尚未清理的条目在上游再次遗漏时会恢复作用。
- 普通上游条目随来源增减。关键入口缺失、被提前拦截或来源异常时，对应构建会阻止发布，继续使用上次成功的订阅。请先查明变化，再决定是否补入精确规则。
- 本地独有规则和共享依赖沿用半年复审。电脑端 OpenAI 补丁只接受 `full:` 精确主机。新增上游整站规则仍须通过现有允许范围和拒绝记录检查。

## 自定义规则的边界

主机名每行一条，国际化域名用 Punycode。用 `#` 注释或停用规则。没有区名时默认走普通代理。支持的等价写法见[配置文件注释](../config/custom-proxy.rules)。

- `[ai-v2rayn]` 仅接受精确主机，适用于三份 v2rayN 订阅。Shadowrocket 不加载这些条目。
- 同区等价规则合并，跨区相同规则报错。优先匹配更深的域名，同一基域按精确、`*.`、`+.` 的顺序匹配。
- 不接受网址、端口、IP、本地域名、任意正则或中间通配符。会拒绝部分过宽范围，如 `+.co.uk` 和 `*.googleapis.com`。保护名单无法覆盖所有共享平台。
- 自定义规则先于 Johnshall 的普通代理和直连。已被专用业务或广告完整覆盖的规则可能跳过，数量见 Actions 摘要。小火箭会在整站规则之前保留相关广告子域的拦截。
- 如果第 3 版识别到 BitBrowser 进程，即使某个域名写在普通代理区，仍可能走 AI 节点。需要按网站区分时选第 4 版。

## 审核与复审

官方文档核查按已验证的成品规则顺序判断 AI 覆盖，包含实际生效的自定义 AI 主机。提前拦截、普通代理、仅进程匹配以及直连均不计入 AI 域名覆盖。未覆盖的共享服务不一定需要补充。

[OpenAI](../data/review-queue.md) 和 [Gemini / Claude](../data/ai-review-queue.md) 清单顶部列出待审和到期数量。未覆盖仅表示该范围没有专用分流规则，可能已明确拒绝，也可能只批准了其中的具体主机。已覆盖项沿用对应依赖组的复审日期。通知送达时间单独保留。

先看[域名与广告核查](routing-audit-2026-12-25.md)。新增共享依赖时，核对业务必要性、来源和普通网站的反向样本。不要因某个子域被使用就把整个 Google、CDN 或云平台划入 AI 出口。

| 范围 | 待审与记录 | 规则入口 |
|---|---|---|
| OpenAI | [审核清单](../data/review-queue.md) · [不通过记录](../config/review-decisions.json) | [两端补丁](../config/manual-openai.rules) · [电脑端扩展](../config/v2rayn/openai-extra.rules) |
| Gemini 和 Claude | [审核清单](../data/ai-review-queue.md) · [不通过记录](../config/ai-review-decisions.json) | [已审核业务规则](../config/ai-services.rules) |
| BitBrowser | [域名与来源](../data/bitbrowser_domains.txt) | [专属进程](../config/v2rayn/verified-processes.txt) |
| 现有依赖 | [官方资料变化](../data/ai-docs-review.md) · [路由冲突](../data/routing-conflicts.json) | [已批准依赖复审](../config/approved-dependency-review.json) |

**OpenAI 不通过或续期**　在 Run workflow 填写清单里的完整规则 `reject_rule`、理由 `reject_reason`，可选 `review_months` 为 6 或 12。留空沿用已有间隔或默认值。新登记须匹配已发布的待审候选。只有实际复审后才更新日期。

**Gemini 和 Claude**　在独立记录中按服务和规则维护理由与 `reviewed_at`。默认半年复审，到期只提醒。批准时同步核对允许范围和不通过记录，删除拒绝项本身不会放行。

## 验证、发布和通知

运行完整回归测试用 Python 3.12，在仓库根目录执行以下命令。

```bash
python -m unittest discover -s tests -v
```

[构建入口](../scripts/run_dual.py) 分开维护 [Shadowrocket 基线](../data/ai-shadowrocket-sources.json) 和 [v2rayN 基线](../data/v2rayn-sources.json)。两份双节点版复用单节点构建结果。检查来源 SHA-256、数量、Voice IP、匹配顺序与出站后，[发布脚本](../scripts/publish_dual.py) 合并推送通过校验的变更。双节点版的上游变化沿用本次单节点构建记录。仅改节点备注时，即使上游没有变化，订阅也可能更新。单节点构建或发布校验失败时，三份 v2rayN 订阅都保留旧版。若仅某个双节点版本渲染失败，则只有该版保留旧文件。若构建期间主分支更新，工作流会重新拉取并重建一次。

在 GitHub 仓库的 Settings → Secrets and variables → Actions 配置 `TELEGRAM_BOT_TOKEN` 和 `TELEGRAM_CHAT_ID`，先向机器人发送 `/start`。旧提交曾包含 Chat ID，改用 Secret 不会清除历史记录。

每次运行发送一条合并报告，分别列出四份订阅的实际状态。通知失败不会撤销已发布内容，送达未确认时不写提醒回执。排查时分别查看构建、发布、通知和回执步骤。

## 历史依据

[11 月 23 日审核](review-decisions-2026-11-23.md) · [11 月 24 日审核](review-decisions-2026-11-24.md) · [整理前的完整 README](https://github.com/rileyaaa/shadowrocket-openai-pac/blob/aee8132d2c4ca279b99e99905e07abfcb37cebc3/README.md)

历史 README 保留历次回退、上游解析、LiveKit 例外和发布保护的演变。当前订阅地址以[首页](../README.md)为准。
