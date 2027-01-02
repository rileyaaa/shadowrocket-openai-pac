# Gemini / Claude 官方网络文档变更记录

## 2026-12-31 — 全量复审完成

按两端已发布的规则顺序核对 21 组已批准项目、22 项 OpenAI 拒绝记录及 18 项 Gemini / Claude 拒绝记录。后者包含两个已改为精确主机的历史后缀。复审不改变出口，下次复审为 2027-06-30。

- [V2Fly](https://github.com/v2fly/domain-list-community/blob/master/data/google-deepmind) 将 `google.ai` 归在搜索 AI Mode。[Gemini 官方清单](https://knowledge.workspace.google.com/admin/generative-ai/gemini-app/gemini-app-firewall-settings) 未要求放行整个后缀。维持普通代理，保留 `ai.google` 及 Gemini 专用入口原规则。
- 用现有官方快照重新计算覆盖。电脑端的 `www.gstatic.com` 和 `fonts.gstatic.com` 已命中自定义 AI 规则。手机不变。未覆盖项包含共享资源，不能直接作为漏分流清单。
- [OpenAI](https://help.openai.com/en/articles/9247338) 的共享登录与支付依赖维持原范围，电脑专用 SDK 例外不扩大。电脑端的 `r.openai.com` 仍由广告规则优先处理。
- [Claude Code](https://code.claude.com/docs/en/network-config) 的登录、下载和连接器主机保持原有覆盖。共享 hCaptcha 与 Google Storage 继续走原规则。保留 Muse 和 BitBrowser 的既有范围。

本轮核对上游来源、官方文档、审核范围与静态命中，未逐台验证服务可达性。

## 2026-12-26 — 复核完成

截至 12 月 20 日的文档快照未产生新的待处理批次。保留 12 月 25 日的审核结论。下方各批次的未覆盖项记录当时的观察结果，当前域名决定见 [Gemini / Claude 审核记录](ai-review-queue.md)。

## 2026-12-25 — 复审完成

截至 12 月 20 日的三批变更和首次基线已复核。保留原始观察及官方快照供后续差异检查。参见[本轮审核结论](../docs/routing-audit-2026-12-25.md)。

- 12 月 6 日新增的 hCaptcha 用于登录验证，属于跨站共享服务，保留原路由，仍有直接连接第三方的风险。api.github.com 为通用代码服务，不提升到 AI。
- 12 月 13 日 Cloudflare 验证主机已获精确覆盖。Plotly 属共享库，开发文档、脚本和图片名不授权。未增加共享 CDN 规则。
- 12 月 20 日 claude.dev 已覆盖，示例主机、脚本与日志文件名不纳入分流。三批共同提及的 Google Fonts、Google Storage 和 Mintlify 仍是多业务依赖。
- Gemini 既有普通登录、搜索、地图、字体、分析和广告保持原策略。新审批的专用入口详见复审登记，不按防火墙允许清单扩大至共享父域。

## 2026-11-24 — 首次基线（已审核）

**审核结论：已处理，无需调整两端分流规则。** 本次是首次建立官方文件主机集合，并非确认官方当天新增全部主机；以下原始自动观察明细保留供追溯。

依据：2026-11-24 定时运行 [45398987434](https://github.com/rileyaaa/shadowrocket-openai-pac/actions/runs/45398987434)；首次快照 `data/ai-official-docs.json`；人工核对 [Gemini App firewall settings](https://knowledge.workspace.google.com/admin/generative-ai/gemini-app/gemini-app-firewall-settings) 与 [Claude Code network configuration](https://code.claude.com/docs/en/network-config) 的可获取官方正文。

| 服务 | 已分类主机 | 两端均已完整覆盖 | 两端均未完整覆盖 | 其他观察项 | 审核决定 |
|---|---:|---:|---:|---:|---|
| Gemini | 26 | 1 | 25 | 8 | 不新增专用规则 |
| Claude | 26 | 23 | 3 | 96 | 不新增专用规则 |

- **Gemini：** 官方防火墙清单含 34 项（26 项已分类、8 项其他观察），目的为保障 Gemini 可访问相关 Google/Workspace 服务，非 AI 独占出口清单。核心 `gemini.google.com` 已覆盖；其余 25 项为共享 Google API、搜索/辅助后端、图片、字体、地图、Play、脚本等主机，缺少必须走同一 AI 专用出口的证据。8 项其他观察（YouTube 图片/视频、DoubleClick、Analytics、Tag Manager 等）亦属共享服务。维持既有 Johnshall 路由和广告规则；不把整个 Google 或其共享 API/CDN 纳入 AI 层。
- **Claude：** 已覆盖的 23 项保留原规则，包括官方 API、认证、下载、MCP、浏览器桥接、Claude 内容域和两个已批准的精确 Datadog 遥测主机。未完整覆盖的 `fonts.googleapis.com` 和 `mintlify.b-cdn.net` 不在可获取的 Claude Code 必需连接表中，属共享字体/文档基础设施；`storage.googleapis.com` 是官方明确列出的共享 Cloud Storage 端点（插件元数据、安装统计、部分签名制品上传，以及较旧版本安装/更新），但同一主机承载其他项目的存储请求，不能凭域名区分租户。官方还说明制品发布在此主机受阻时可回退到 API；本次不增加共享主机专用规则，保持原普通路由，若实际插件或制品业务失败再依据客户端日志评估。
- **Claude 其他 96 项：** 该集合是宽松页面文本提取结果，不是官方必需域名清单。诸如 `raw.githubusercontent.com`、`formulae.brew.sh`、`registry.npmjs.org` 确有文档说明的发布说明、特定安装方式的更新或软件包下载用途，但为通用服务，维持原路由；其余包含导航、文档托管/CDN、示例地址，以及 `.js`、`.png`、`.otf`、组件名等误识别文本，未发现有充分证据的新 AI 专属入口，不作为批准候选。
- **处理边界：** 不修改官方比较快照、生成订阅、人工规则、节点、通知或排程。本次为官方文档与已有双端覆盖报告的静态审核，不代表实际客户端已验证全部请求出口。原始主机集合仍供下次定时比较；未来实际变化另行审核。

### 原始观察明细（首次基线）

### gemini — gemini_app_firewall
- 新增：`apis.google.com`
- 新增：`content-autofill.googleapis.com`
- 新增：`csp.withgoogle.com`
- 新增：`encrypted-tbn0.gstatic.com`
- 新增：`encrypted-tbn1.gstatic.com`
- 新增：`encrypted-tbn2.gstatic.com`
- 新增：`encrypted-tbn3.gstatic.com`
- 新增：`fonts.googleapis.com`
- 新增：`fonts.gstatic.com`
- 新增：`gemini.google.com`
- 新增：`jnn-pa.googleapis.com`
- 新增：`lh3.google.com`
- 新增：`lh3.googleusercontent.com`
- 新增：`lh5.googleusercontent.com`
- 新增：`maps.googleapis.com`
- 新增：`maps.gstatic.com`
- 新增：`ogads-pa.clients6.google.com`
- 新增：`ogs.google.com`
- 新增：`optimizationguide-pa.googleapis.com`
- 新增：`play.google.com`
- 新增：`ssl.gstatic.com`
- 新增：`streetviewpixels-pa.googleapis.com`
- 新增：`waa-pa.clients6.google.com`
- 新增：`www.google.com`
- 新增：`www.googleapis.com`
- 新增：`www.gstatic.com`
- 未分类主机新增（仅观察）：`googleads.g.doubleclick.net`
- 未分类主机新增（仅观察）：`i.ytimg.com`
- 未分类主机新增（仅观察）：`static.doubleclick.net`
- 未分类主机新增（仅观察）：`td.doubleclick.net`
- 未分类主机新增（仅观察）：`www.google-analytics.com`
- 未分类主机新增（仅观察）：`www.googletagmanager.com`
- 未分类主机新增（仅观察）：`www.youtube.com`
- 未分类主机新增（仅观察）：`yt3.ggpht.com`
- shadowrocket_ai：25 项未由当前审核规则完整覆盖，仅供人工确认
  - apis.google.com
  - content-autofill.googleapis.com
  - csp.withgoogle.com
  - encrypted-tbn0.gstatic.com
  - encrypted-tbn1.gstatic.com
  - encrypted-tbn2.gstatic.com
  - encrypted-tbn3.gstatic.com
  - fonts.googleapis.com
  - fonts.gstatic.com
  - jnn-pa.googleapis.com
  - lh3.google.com
  - lh3.googleusercontent.com
  - lh5.googleusercontent.com
  - maps.googleapis.com
  - maps.gstatic.com
  - ogads-pa.clients6.google.com
  - ogs.google.com
  - optimizationguide-pa.googleapis.com
  - play.google.com
  - ssl.gstatic.com
  - streetviewpixels-pa.googleapis.com
  - waa-pa.clients6.google.com
  - www.google.com
  - www.googleapis.com
  - www.gstatic.com
- v2rayn：25 项未由当前审核规则完整覆盖，仅供人工确认
  - apis.google.com
  - content-autofill.googleapis.com
  - csp.withgoogle.com
  - encrypted-tbn0.gstatic.com
  - encrypted-tbn1.gstatic.com
  - encrypted-tbn2.gstatic.com
  - encrypted-tbn3.gstatic.com
  - fonts.googleapis.com
  - fonts.gstatic.com
  - jnn-pa.googleapis.com
  - lh3.google.com
  - lh3.googleusercontent.com
  - lh5.googleusercontent.com
  - maps.googleapis.com
  - maps.gstatic.com
  - ogads-pa.clients6.google.com
  - ogs.google.com
  - optimizationguide-pa.googleapis.com
  - play.google.com
  - ssl.gstatic.com
  - streetviewpixels-pa.googleapis.com
  - waa-pa.clients6.google.com
  - www.google.com
  - www.googleapis.com
  - www.gstatic.com
### claude — claude_code_network
- 新增：`*.claudemcpcontent.com`
- 新增：`*.claudeusercontent.com`
- 新增：`*.frame.claudeusercontent.com`
- 新增：`academy.claude.com`
- 新增：`api.anthropic.com`
- 新增：`assets-proxy.anthropic.com`
- 新增：`assets.claude.ai`
- 新增：`bridge.claudeusercontent.com`
- 新增：`browser-intake-us5-datadoghq.com`
- 新增：`claude.ai`
- 新增：`claude.com`
- 新增：`claudemcpcontent.com`
- 新增：`code.claude.com`
- 新增：`downloads.claude.ai`
- 新增：`fonts.googleapis.com`
- 新增：`http-intake.logs.us5.datadoghq.com`
- 新增：`mcp-proxy.anthropic.com`
- 新增：`mintlify.b-cdn.net`
- 新增：`platform.claude.com`
- 新增：`sso.claude.com`
- 新增：`status.anthropic.com`
- 新增：`storage.googleapis.com`
- 新增：`support.claude.com`
- 新增：`trust.anthropic.com`
- 新增：`www.anthropic.com`
- 新增：`www.claude.com`
- 未分类主机新增（仅观察）：`-review.googlesource.com`
- 未分类主机新增（仅观察）：`android-chrome-192x192.png`
- 未分类主机新增（仅观察）：`antalytics-loader.js`
- 未分类主机新增（仅观察）：`anthropicsans-text-bold-static.otf`
- 未分类主机新增（仅观察）：`anthropicsans-text-bolditalic-static.otf`
- 未分类主机新增（仅观察）：`anthropicsans-text-medium-static.otf`
- 未分类主机新增（仅观察）：`anthropicsans-text-mediumitalic-static.otf`
- 未分类主机新增（仅观察）：`anthropicsans-text-regular-static.otf`
- 未分类主机新增（仅观察）：`anthropicsans-text-regularitalic-static.otf`
- 未分类主机新增（仅观察）：`anthropicsans-text-semibold-static.otf`
- 未分类主机新增（仅观察）：`anthropicsans-text-semibolditalic-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-display-bold-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-display-medium-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-display-regular-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-display-regularitalic-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-display-semibold-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-text-bold-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-text-bolditalic-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-text-medium-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-text-mediumitalic-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-text-regular-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-text-regularitalic-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-text-semibold-static.otf`
- 未分类主机新增（仅观察）：`anthropicserif-text-semibolditalic-static.otf`
- 未分类主机新增（仅观察）：`apple-touch-icon.png`
- 未分类主机新增（仅观察）：`browserconfig.xml`
- 未分类主机新增（仅观察）：`button.css`
- 未分类主机新增（仅观察）：`caret-down.svg`
- 未分类主机新增（仅观察）：`cdn.jsdelivr.net`
- 未分类主机新增（仅观察）：`cdn.tailwindcss.com`
- 未分类主机新增（仅观察）：`cdnjs.cloudflare.com`
- 未分类主机新增（仅观察）：`check.svg`
- 未分类主机新增（仅观察）：`claude-code.mintlify.site`
- 未分类主机新增（仅观察）：`code.jquery.com`
- 未分类主机新增（仅观察）：`components.code`
- 未分类主机新增（仅观察）：`components.li`
- 未分类主机新增（仅观察）：`components.pre`
- 未分类主机新增（仅观察）：`components.span`
- 未分类主机新增（仅观察）：`components.strong`
- 未分类主机新增（仅观察）：`components.tbody`
- 未分类主机新增（仅观察）：`components.td`
- 未分类主机新增（仅观察）：`components.th`
- 未分类主机新增（仅观察）：`components.thead`
- 未分类主机新增（仅观察）：`components.tr`
- 未分类主机新增（仅观察）：`components.ul`
- 未分类主机新增（仅观察）：`consent-loader.js`
- 未分类主机新增（仅观察）：`corp-ca.pem`
- 未分类主机新增（仅观察）：`d.classlist.add`
- 未分类主机新增（仅观察）：`d.classlist.remove`
- 未分类主机新增（仅观察）：`d.setattribute`
- 未分类主机新增（仅观察）：`dark.svg`
- 未分类主机新增（仅观察）：`docs.github.com`
- 未分类主机新增（仅观察）：`docs.json`
- 未分类主机新增（仅观察）：`document.documentelement`
- 未分类主机新增（仅观察）：`example.com`
- 未分类主机新增（仅观察）：`favicon-16x16.png`
- 未分类主机新增（仅观察）：`favicon-32x32.png`
- 未分类主机新增（仅观察）：`favicon.ico`
- 未分类主机新增（仅观察）：`fonts.gstatic.com`
- 未分类主机新增（仅观察）：`formulae.brew.sh`
- 未分类主机新增（仅观察）：`github.com`
- 未分类主机新增（仅观察）：`googlesource.com`
- 未分类主机新增（仅观察）：`light.svg`
- 未分类主机新增（仅观察）：`llms.txt`
- 未分类主机新增（仅观察）：`localstorage.getitem`
- 未分类主机新增（仅观察）：`magnifying-glass.svg`
- 未分类主机新增（仅观察）：`mintcdn.com`
- 未分类主机新增（仅观察）：`mintlify.com`
- 未分类主机新增（仅观察）：`nav-tab-click.js`
- 未分类主机新增（仅观察）：`network-config.md`
- 未分类主机新增（仅观察）：`network-config.mdx`
- 未分类主机新增（仅观察）：`node.js`
- 未分类主机新增（仅观察）：`plugins-anchor-redirect.js`
- 未分类主机新增（仅观察）：`props.components`
- 未分类主机新增（仅观察）：`proxy.example.com`
- 未分类主机新增（仅观察）：`raw.githubusercontent.com`
- 未分类主机新增（仅观察）：`registry.npmjs.org`
- 未分类主机新增（仅观察）：`root.dark`
- 未分类主机新增（仅观察）：`schema.org`
- 未分类主机新增（仅观察）：`settings-anchor-redirect.js`
- 未分类主机新增（仅观察）：`settings.json`
- 未分类主机新增（仅观察）：`sitemap.xml`
- 未分类主机新增（仅观察）：`style.css`
- 未分类主机新增（仅观察）：`tls.getcacertificates`
- 未分类主机新增（仅观察）：`toc-collapse.js`
- 未分类主机新增（仅观察）：`u0026.danger`
- 未分类主机新增（仅观察）：`u0026.flat`
- 未分类主机新增（仅观察）：`u0026.ghost`
- 未分类主机新增（仅观察）：`u0026.outline`
- 未分类主机新增（仅观察）：`u0026.primary`
- 未分类主机新增（仅观察）：`u0026.secondary`
- 未分类主机新增（仅观察）：`u0026.underline`
- 未分类主机新增（仅观察）：`unpkg.com`
- 未分类主机新增（仅观察）：`vnd.amazon.eventstream`
- 未分类主机新增（仅观察）：`www.linkedin.com`
- 未分类主机新增（仅观察）：`x.com`
- shadowrocket_ai：3 项未由当前审核规则完整覆盖，仅供人工确认
  - fonts.googleapis.com
  - mintlify.b-cdn.net
  - storage.googleapis.com
- v2rayn：3 项未由当前审核规则完整覆盖，仅供人工确认
  - fonts.googleapis.com
  - mintlify.b-cdn.net
  - storage.googleapis.com

## 2026-12-06 — 官方文件變更（已审核）

### claude — claude_code_network
- 未分类主机新增（仅观察）：`*.hcaptcha.com`
- 未分类主机新增（仅观察）：`api.github.com`
- 未分类主机新增（仅观察）：`hcaptcha.com`
- shadowrocket_ai：3 项未由当前审核规则完整覆盖，仅供人工确认
  - fonts.googleapis.com
  - mintlify.b-cdn.net
  - storage.googleapis.com
- v2rayn：3 项未由当前审核规则完整覆盖，仅供人工确认
  - fonts.googleapis.com
  - mintlify.b-cdn.net
  - storage.googleapis.com

## 2026-12-13 — 官方文件變更（已审核）

### claude — claude_code_network
- 未分类主机新增（仅观察）：`cdn.plot.ly`
- 未分类主机新增（仅观察）：`challenges.cloudflare.com`
- 未分类主机新增（仅观察）：`developers.cloudflare.com`
- 未分类主机新增（仅观察）：`sandboxing-anchor-redirect.js`
- 未分类主机新增（仅观察）：`vs-code-anchor-redirect.js`
- 未分类主机新增（仅观察）：`vs-code-prompt-box.png`
- 未分类主机新增（仅观察）：`vs-code-window-parts.png`
- shadowrocket_ai：3 项未由当前审核规则完整覆盖，仅供人工确认
  - fonts.googleapis.com
  - mintlify.b-cdn.net
  - storage.googleapis.com
- v2rayn：3 项未由当前审核规则完整覆盖，仅供人工确认
  - fonts.googleapis.com
  - mintlify.b-cdn.net
  - storage.googleapis.com

## 2026-12-20 — 官方文件變更（已审核）

### claude — claude_code_network
- 未分类主机新增（仅观察）：`claude.dev`
- 未分类主机新增（仅观察）：`desktop-anchor-redirect.js`
- 未分类主机新增（仅观察）：`git.example.com`
- 未分类主机新增（仅观察）：`main.log`
- shadowrocket_ai：3 项未由当前审核规则完整覆盖，仅供人工确认
  - fonts.googleapis.com
  - mintlify.b-cdn.net
  - storage.googleapis.com
- v2rayn：3 项未由当前审核规则完整覆盖，仅供人工确认
  - fonts.googleapis.com
  - mintlify.b-cdn.net
  - storage.googleapis.com

## 2027-01-02 — 官方文件變更

### claude — claude_code_network
- 移除：`mintlify.b-cdn.net`
- 未分类主机移除：`caret-down.svg`
- 未分类主机移除：`check.svg`
- 未分类主机移除：`magnifying-glass.svg`
- shadowrocket_ai：2 项未完整命中 AI 专用规则，仅供人工确认
  - fonts.googleapis.com
  - storage.googleapis.com
- v2rayn：2 项未完整命中 AI 专用规则，仅供人工确认
  - fonts.googleapis.com
  - storage.googleapis.com
