# 2026-12-25 分流与广告核查

## 结论

保留前三份订阅的匹配范围。第四份只移除 BitBrowser 专属进程覆盖，解决在该进程中普通网页也固定走台湾的问题。继续拦截原广告列表，不因某个主机带有统计或追踪用途就扩大封锁。审核结果不改变历史复审日期。

| 第四份产物的样本 | 结果 |
|---|---|
| ChatGPT、Gemini、Claude、官方 Voice 目的 IP | 台湾 |
| 11 个 BitBrowser 审核域名 | 台湾，所有浏览器均适用 |
| www.google.com、mail.google.com、github.com、api.ipify.org | 西雅图 |
| www.baidu.com、www.qq.com、bitbrowser.com、回环 | 直连 |
| ad.12306.cn、r.openai.com | 拦截 |

对导出数组按顺序核对域名，包含 90,431 个域名条件、1,021 个 IP 条件、0 个进程条件。60,132 条拦截已包含在规则统计中。以上为本次快照，后续随上游更新。发布时对照经验证的单节点源逐字段校验，另有 [25 个业务入口及 69 个反向样本](../scripts/route_semantics.py)。[运行时验证](ai-egress-validation.md)覆盖其中部分样本。

## 哪些范围仍需留意

- [BitBrowser 公告](https://www.bitbrowser.cn/blog/_gftz_btllqyhqzy__)对应 bitbrowser.cn、bitbrowser.net、bitbrowser.ru。[其余八个](../data/bitbrowser_domains.txt)为用户指定的 todetect.cn、todetect.net、ip-api.com、ip123.in、ip234.in、chuhai2345.com、lumtest.com、brdtest.com。用这些站点测试普通出口会产生偏差。小火箭不添加这些专属策略。
- [Gemini 防火墙清单](https://knowledge.workspace.google.com/admin/generative-ai/gemini-app/gemini-app-firewall-settings)包含通用依赖。维持已审专属入口，未将 google.com、googleapis.com、gstatic.com、googleusercontent.com 整站划入 AI。普通账号、邮件、地图与云存储继续按原规则。
- 对照 [OpenAI 网络说明](https://help.openai.com/en/articles/9247338-network-recommendations-for-chatgpt-errors-on-web-and-apps)与 [Claude Code 网络说明](https://code.claude.com/docs/en/network-config)，加强登录、静态资源及工具入口检查。未将 GitHub、npm、hCaptcha 等通用服务整站提升到 AI。v2rayN 现有 Statsig 等共享依赖仍可能匹配其他应用的同主机请求，保留[独立审核记录](../config/approved-dependency-review.json)。后续收窄应先对照实际登录、验证、上传及开发工具调用，避免整站封锁。
- [静态冲突记录](../data/routing-conflicts.json)有一处明确重叠。v2rayN 原广告规则先拦截 r.openai.com，小火箭原 openai.com 后缀优先。[追踪列表](https://pgl.yoyo.org/adservers/serverlist.php?onlytrackers=1)收录该主机，也有[用户报告](https://github.com/anthropics/claude-code/issues/82049)邮件跳转可能经过它。未证实所有邮件都依赖它。维持两端原顺序，不扩大拦截。若出现邮件链接打不开，先查实际命中记录，避免直接放行整个追踪列表。
- 域名和 IP 无法区分同一主机上的不同用途。静态审核不能排除动态 DNS、外部代理、未知新域名或应用内嵌广告造成的偏差。新增候选继续进入[审核队列](../data/ai-review-queue.md)。

## 补充核查 · 哪些目标可能直连，哪些范围偏宽

以[发布快照 43d988e](https://github.com/rileyaaa/shadowrocket-openai-pac/commit/43d988edeb17ab272fb61a153f762766cc276cf6)为准。此次只审查，不变更规则、审核日期或例外政策。下表适用于目的域名可见、流量已交给规则核心的第 4 版。第 3 版对已识别的 BitBrowser 进程另有优先规则，第 2 版把两种代理都交给活动节点。

### 会不会暴露本地公网 IP

| 层次 | 实际结果 | 判断 |
|---|---|---|
| Claude 第一方 | API、登录、令牌刷新、SSO、下载、MCP、Chrome 桥接、Artifact 与组件等 20 个正向样本走台湾 | 未发现这些样本直连。相似但不属于该后缀的 claude.ai.example.org 落到最终直连 |
| Claude 登录验证码 | hcaptcha.com、js.hcaptcha.com、newassets.hcaptcha.com、api.hcaptcha.com 均直连。challenges.cloudflare.com 走台湾 | 触发时 hCaptcha 可能看到本地公网出口。仅凭路由无法断言 Anthropic 收到了该 IP |
| Claude Code 与内容依赖 | registry.npmjs.org、formulae.brew.sh、cdnjs.cloudflare.com、cdn.tailwindcss.com、code.jquery.com、unpkg.com、cdn.plot.ly 直连。GitHub、Google Storage、Google Fonts 和 cdn.jsdelivr.net 样本走西雅图 | 取决于安装方式和具体内容。共享下载站也会被其他程序使用 |
| OpenAI | 对官方清单中 31 个域名或通配样本及另 7 个业务样本逐项核查，均走台湾 | 通配项采用具体子域测试。r.openai.com 是另行核查的广告例外 |
| Gemini | 官方防火墙页 34 个样本中，gemini.google.com 走台湾，28 个走西雅图，5 个广告或分析目标被拦截 | 未发现这组样本直连。防火墙清单不能直接转成 AI 专用清单 |
| BitBrowser | 11 个已审域名及每个域名的一个模拟子域都走台湾 | 即使从普通浏览器访问也生效。仍由原批准范围决定 |

[Claude Code 网络说明](https://code.claude.com/docs/en/network-config)列明登录时可能触发验证码。若要求登录链上的第三方也看不到本地 IP，优先评估把 hCaptcha 放在普通代理层。这样会影响所有站点的 hCaptcha，且可能造成验证码与登录出口不同。现有反向检查禁止把它加入 AI 专用层。需要先做实际登录验证，再决定是否调整。不要把整个 npm、Cloudflare 或 Google 基础设施切到台湾。

域名规则无法保护未进入核心的应用请求。仅开系统代理时尤其要留意命令行程序、WSL、独立代理和 NO_PROXY。核心若只看到裸 IP 且无法还原目的域名，未匹配连接可能直连。本次 859 个官方 Voice 地址两端一致，与显式广告和普通代理网段无重叠。4.150.28.152 命中台湾，相邻的 4.150.28.153 直连。不能用扩大云厂商 IP 段来解决这个问题。

### 哪些范围偏宽

1. **原 Johnshall 的关键词**。gle 会命中 single.cn、triangle.cn 和 www.eagle.cn，aws 会命中 www.laws.cn，amazon 会命中 www.amazon.cn。前几项用于证明子串误匹配，不代表网站实际存在。离线单独移除 gle 或 aws 后，这些对应样本恢复直连。建议优先用确有需要的服务后缀替代短关键词，保留原本应代理的 Google 区域站和 AWS 服务测试。
2. **原普通代理的其他范围**。www.douyin.com、www.weather.com.cn、www.bmw.com.cn 均走西雅图。douyin.com 裸域按显式规则直连。不能假设所有国内网站直连，也不应把整个 .cn 强制直连。原标注 WhatsApp 的 34.224.0.0/12 和 18.194.0.0/15 共覆盖 1,179,648 个地址，样本 IP 均走西雅图，需单独核实用途。
3. **台湾专用层**。v2rayN 五个 [Statsig 共享后缀](https://docs.statsig.com/infrastructure/statsig_domains)连 www.statsig.com 和 docs.statsig.com 也会覆盖。小火箭两者直连。两端的 Intercom、SendGrid、LiveKit 共享后缀及 Stripe、Cloudflare 的精确主机都有跨应用影响。优先复核 Statsig 站点与 SDK 的差别，保留已有用户特批，避免把收窄变成新的直连缺口。
4. **候选范围**。审核队列中八个 Claude 拒绝项的裸域目前均回落直连，尚无足够证据视作官方必需入口。十三个 Gemini 待审项的裸域中十二个已走西雅图，antigravity.google.com 本身已有精确台湾规则，待审的是扩展到全部子域。

### 两端顺序与广告

将两端所有显式完整域名与后缀的根名称合并去重，按各自顺序检查精确、后缀、关键词和通配匹配。共 90,272 个名称，包含 localhost 等本地项。统计的是规则样本，不能代表流量占比、子域全集或在线服务数量。

| 小火箭 | 第 4 版 | 样本数 |
|---|---|---:|
| 拦截 | 拦截 | 58,745 |
| 西雅图 | 西雅图 | 30,129 |
| 台湾 | 台湾 | 133 |
| 直连 | 直连 | 2 |
| 西雅图 | 拦截 | 1,245 |
| 台湾 | 拦截 | 1 |
| 直连 | 台湾 | 17 |

其中 1,243 个小火箭广告规则名称被更早的普通代理匹配，1,147 个源于 cloudfront.net。另两个是被 v2rayN 广告父域覆盖的普通代理子域。ads.bing.com、ads.linkedin.com、ads.mozilla.org 都存在两端差异。其余差异为 r.openai.com 及 v2rayN 的 11 个 BitBrowser、5 个 Statsig 和 1 个 Datadog 例外。上文的单处冲突仅指 v2rayN 广告与专用业务层。建议先复核具体广告主机，避免整段封锁共享 CDN。这里未模拟小火箭的 URL Rewrite、MITM、DNS 和设备旁路。

### 第 4 版核心测试

用 v2rayN 7.23.4 组件从本地 URL 导入正式 JSON，在隔离 Linux 虚拟机使用 sing-box 1.13.21。保留路由顺序和目标标签，以本地 Hysteria2、VLESS WS TLS 和直连标记服务识别选路。直连标签也接到本地测试接收器，未向外部站点发送流量。每个活动节点各测 395 个目标，得到台湾 250、西雅图 77、直连 56、拒绝 12，拒绝均核对核心日志。共 790 次，两个活动节点的选路一致。其余三版做静态比对。未验证真实 Windows TUN、登录会话、DNS、WebRTC、UDP 语音及公网 IP。

<details>
<summary>展开查看 395 个测试目标与两轮共同结果（含模拟子域、边界样本和裸 IP）</summary>

**台湾（250）**

- `4.150.28.152`、`ab.chatgpt.livekit.cloud`、`ai.google`、`ai.google.com`、`ai.google.dev`、`ai.studio`
- `aicode.googleapis.com`、`aida.googleapis.com`、`aisandbox-pa.googleapis.com`、`aistudio.google.com`、`alkalicore-pa.clients6.google.com`、`alkalimakersuite-pa.clients6.google.com`
- `android.chat.openai.com`、`anthropic.com`、`antigravity-cli-auto-updater-974169037036.us-central1.run.app`、`antigravity-hub-auto-updater-974169037036.us-central1.run.app`、`antigravity-pa.googleapis.com`、`antigravity-unleash.goog`
- `antigravity.google`、`antigravity.google.com`、`antigravity.googleapis.com`、`api.anthropic.com`、`api.claude.ai`、`api.openai.com`
- `appsgenaiserver-pa.clients.google.com`、`appsgenaiserver-pa.clients6.google.com`、`appsgenaiserver-pa.googleapis.com`、`artifact.frame.claudeusercontent.com`、`assets-proxy.anthropic.com`、`auth.claude.ai`
- `auth.openai.com`、`auth0.openai.com`、`bard.google.com`、`bitbrowser.cn`、`bitbrowser.net`、`bitbrowser.ru`
- `brdtest.com`、`bridge.claudeusercontent.com`、`browser-intake-datadoghq.com`、`browser-intake-us5-datadoghq.com`、`businessaicode.eu.rep.googleapis.com`、`businessaicode.googleapis.com`
- `businessaicode.mtls.googleapis.com`、`businessaicode.us.rep.googleapis.com`、`cdn.claude.ai`、`cdn.openaimerge.com`、`cdn.platform.openai.com`、`cdn.workos.com`
- `challenges.cloudflare.com`、`chat.com`、`chat.openai.com`、`chat.openai.com.cdn.cloudflare.net`、`chatgpt-async-webps-prod-test.webpubsub.azure.com`、`chatgpt.com`
- `chatgpt.livekit.cloud`、`chatgpt.site`、`chatkit.world`、`chuhai2345.com`、`clau.de`、`claude.ai`
- `claude.app`、`claude.com`、`claude.dev`、`claude.new`、`claude.site`、`claudemcpcontent.com`
- `claudeusercontent.com`、`cloudaicompanion.googleapis.com`、`cloudcode-pa.googleapis.com`、`code.claude.com`、`codex.openai.com`、`console.anthropic.com`
- `crixet.com`、`ct.sendgrid.net`、`daily-cloudcode-pa.googleapis.com`、`deepmind.com`、`deepmind.google`、`desktop.chat.openai.com`
- `docs.statsig.com`、`downloads.claude.ai`、`example.auth.openai.com`、`example.chatgpt.com`、`example.ct.sendgrid.net`、`example.intercom.io`
- `example.intercomcdn.com`、`example.oaistatic.com`、`example.oaistatsig.com`、`example.oaiusercontent.com`、`example.openai.com`、`featureassets.org`
- `featuregates.org`、`files.claudeusercontent.com`、`flow.google`、`flow.google.com`、`forwarder.workos.com`、`frontend-apps-multi-region.workos.com`
- `gemini.google`、`gemini.google.com`、`gemini.gstatic.com`、`geminiweb-pa.clients.google.com`、`geminiweb-pa.clients6.google.com`、`generativeai.google`
- `generativelanguage.googleapis.com`、`host.livekit.cloud`、`http-intake.logs.us5.datadoghq.com`、`humb.apple.com`、`images.workoscdn.com`、`intercom.io`
- `intercomcdn.com`、`ios.chat.openai.com`、`ip-api.com`、`ip123.in`、`ip234.in`、`js.intercomcdn.com`
- `js.stripe.com`、`jules.google`、`jules.google.com`、`jules.googleapis.com`、`labs.google`、`labs.google.com`
- `labstailwind.pa.googleapis.com`、`lumtest.com`、`makersuite.google.com`、`mcp-proxy.anthropic.com`、`notebook.cloud.google`、`notebook.cloud.google.com`
- `notebook.google`、`notebook.google.com`、`notebooklm-pa.googleapis.com`、`notebooklm.cloud.google`、`notebooklm.cloud.google.com`、`notebooklm.google`
- `notebooklm.google.com`、`notebooklm.googleapis.com`、`o1158394.ingest.us.sentry.io`、`o207216.ingest.sentry.io`、`o207216.ingest.us.sentry.io`、`o33249.ingest.sentry.io`
- `o33249.ingest.us.sentry.io`、`oaistatic.com`、`oaistatsig.com`、`oaiusercontent.com`、`opal.google`、`opal.google.com`
- `openai-api.arkoselabs.com`、`openai-photobooth-demo.vercel.app`、`openai-realtime-solar-system-demo.vercel.app`、`openai.com`、`openai.com.cdn.cloudflare.net`、`openai.fm`
- `openai.qualtrics.com`、`openaiapi-site.azureedge.net`、`openaiassets.blob.core.windows.net`、`openaicom-api-bdcpf8c6d2e9atf6.z01.azurefd.net`、`openaicom.imgix.net`、`openaicomproductionae4b.blob.core.windows.net`
- `platform.claude.com`、`probe.ai.studio`、`probe.aistudio.google.com`、`probe.anthropic.com`、`probe.antigravity-unleash.goog`、`probe.antigravity.google`
- `probe.bard.google.com`、`probe.bitbrowser.cn`、`probe.bitbrowser.net`、`probe.bitbrowser.ru`、`probe.brdtest.com`、`probe.chat.com`
- `probe.chatgpt.com`、`probe.chatgpt.livekit.cloud`、`probe.chatgpt.site`、`probe.chuhai2345.com`、`probe.clau.de`、`probe.claude.ai`
- `probe.claude.app`、`probe.claude.com`、`probe.claude.dev`、`probe.claude.new`、`probe.claude.site`、`probe.claudemcpcontent.com`
- `probe.claudeusercontent.com`、`probe.crixet.com`、`probe.ct.sendgrid.net`、`probe.deepmind.com`、`probe.deepmind.google`、`probe.featureassets.org`
- `probe.featuregates.org`、`probe.flow.google`、`probe.flow.google.com`、`probe.gemini.google`、`probe.gemini.google.com`、`probe.gemini.gstatic.com`
- `probe.generativeai.google`、`probe.host.livekit.cloud`、`probe.intercom.io`、`probe.intercomcdn.com`、`probe.ip-api.com`、`probe.ip123.in`
- `probe.ip234.in`、`probe.jules.google`、`probe.jules.google.com`、`probe.labs.google`、`probe.labs.google.com`、`probe.lumtest.com`
- `probe.makersuite.google.com`、`probe.notebook.google`、`probe.notebook.google.com`、`probe.notebooklm.google`、`probe.notebooklm.google.com`、`probe.oaistatic.com`
- `probe.oaistatsig.com`、`probe.oaiusercontent.com`、`probe.opal.google`、`probe.opal.google.com`、`probe.openai.com`、`probe.openai.com.cdn.cloudflare.net`
- `probe.openai.fm`、`probe.prodregistryv2.org`、`probe.searchgpt.com`、`probe.sora.com`、`probe.statsig.com`、`probe.statsigapi.net`
- `probe.stitch.withgoogle.com`、`probe.todetect.cn`、`probe.todetect.net`、`probe.turn.livekit.cloud`、`prodregistryv2.org`、`production-openaicom-storage.azureedge.net`
- `robinfrontend-pa.googleapis.com`、`rum.browser-intake-datadoghq.com`、`searchgpt.com`、`servd-anthropic-website.b-cdn.net`、`setup.auth.openai.com`、`setup.workos.com`
- `sora.com`、`sso.claude.com`、`statsig.anthropic.com`、`statsig.com`、`statsigapi.net`、`stitch.withgoogle.com`
- `tcr9i.chat.openai.com`、`todetect.cn`、`todetect.net`、`turn.livekit.cloud`、`webchannel-alkalimakersuite-pa.clients6.google.com`、`widget.claudemcpcontent.com`
- `workos.imgix.net`、`ws.chatgpt.com`、`www.intercom.io`、`www.statsig.com`

**西雅图（77）**

- `18.194.0.1`、`34.224.0.1`、`accounts.google.com`、`ai.dev`、`aicode.clients.google.com`、`aicode.clients6.google.com`
- `alkalicore-pa.clients.google.com`、`alkalimakersuite-pa.clients.google.com`、`alkalimakersuiteapplets.pa.clients.google.com`、`alkalimakersuiteapplets.pa.clients6.google.com`、`anthropic.auth0.com`、`antigravity.static.usercontent.goog`
- `api.github.com`、`api.ipify.org`、`apis.google.com`、`calendar.google.com`、`cdn.jsdelivr.net`、`chromium-review.googlesource.com`
- `cn.bing.com`、`content-autofill.googleapis.com`、`csp.withgoogle.com`、`docs.google.com`、`drive.google.com`、`encrypted-tbn0.gstatic.com`
- `encrypted-tbn1.gstatic.com`、`encrypted-tbn2.gstatic.com`、`encrypted-tbn3.gstatic.com`、`fonts.googleapis.com`、`fonts.gstatic.com`、`g.ai`
- `geller-pa.googleapis.com`、`github.com`、`google.com`、`googlevideo.com`、`i.ytimg.com`、`jnn-pa.googleapis.com`
- `lh3.google.com`、`lh3.googleusercontent.com`、`lh5.googleusercontent.com`、`mail.google.com`、`maps.googleapis.com`、`maps.gstatic.com`
- `meet.google.com`、`ogads-pa.clients6.google.com`、`ogs.google.com`、`optimizationguide-pa.googleapis.com`、`photos.google.com`、`play.google.com`
- `proactivebackend-pa.googleapis.com`、`raw.githubusercontent.com`、`single.cn`、`ssl.gstatic.com`、`storage.googleapis.com`、`streetviewpixels-pa.googleapis.com`
- `translate.google.com`、`triangle.cn`、`waa-pa.clients6.google.com`、`webchannel-alkalimakersuite-pa.clients.google.com`、`www.amazon.cn`、`www.bing.com`
- `www.bmw.com.cn`、`www.douyin.com`、`www.eagle.cn`、`www.google.co.jp`、`www.google.co.uk`、`www.google.com`
- `www.google.com.hk`、`www.google.com.tw`、`www.googleapis.cn`、`www.googleapis.com`、`www.gstatic.com`、`www.laws.cn`
- `www.single.cn`、`www.weather.com.cn`、`www.youtube.com`、`youtube.com`、`yt3.ggpht.com`

**直连（56）**

- `1.1.1.1`、`127.0.0.1`、`4.150.28.153`、`8.8.8.8`、`ant.dev`、`anthropic.team`
- `antspace.dev`、`api.hcaptcha.com`、`bitbrowser.com`、`cdn.plot.ly`、`cdn.tailwindcss.com`、`cdnjs.cloudflare.com`
- `chatbotclaude.com`、`claude.ai.example.org`、`claudeacademy.com`、`claudemcpclient.com`、`claudepages.dev`、`claudestudio.com`
- `code.jquery.com`、`dashboard.stripe.com`、`formulae.brew.sh`、`gemma.ai`、`hcaptcha.com`、`js.hcaptcha.com`
- `newassets.hcaptcha.com`、`openaifoundation.org`、`pay.weixin.qq.com`、`registry.npmjs.org`、`unpkg.com`、`weixin.qq.com`
- `www.12306.cn`、`www.163.com`、`www.alipay.com`、`www.apple.com`、`www.baidu.com`、`www.bilibili.com`
- `www.boc.cn`、`www.csdn.net`、`www.douban.com`、`www.gov.cn`、`www.huawei.com`、`www.icbc.com.cn`
- `www.iqiyi.com`、`www.jd.com`、`www.mi.com`、`www.microsoft.com`、`www.pinduoduo.com`、`www.qq.com`
- `www.sina.com.cn`、`www.sohu.com`、`www.taobao.com`、`www.tmall.com`、`www.weibo.com`、`www.xiaohongshu.com`
- `www.youku.com`、`www.zhihu.com`

**拒绝（12）**

- `ad.12306.cn`、`ads.bing.com`、`ads.linkedin.com`、`ads.mozilla.org`、`googleads.g.doubleclick.net`、`pagead2.googlesyndication.com`
- `r.openai.com`、`static.doubleclick.net`、`td.doubleclick.net`、`www.google-analytics.com`、`www.googleadservices.com`、`www.googletagmanager.com`

</details>
