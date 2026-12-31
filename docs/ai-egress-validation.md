# AI 出口与防直连验收清单

此文档用于验证 **OpenAI / ChatGPT / Codex / Voice、Claude / Claude Code 和 Google AI** 的实际出站情况。仓库只维护 [Shadowrocket 配置](../Shadowrocket_Johnshall_AI.conf)、[v2rayN 单节点](../v2rayN_Johnshall_AI.json)、[双节点进程版](../v2rayN_Johnshall_AI_Dual.json) 和 [双节点域名版](../v2rayN_Johnshall_AI_Dual_Domain.json) 四份订阅；本指南不会修改用户设备的防火墙、网络代理或账号信息。

## 审查原则

- **OpenAI / Claude**：核心账号、API、登录、模型、文件、WebSocket 与经核实的官方辅助依赖应由 AI 出口承载。共享供应商域名只按必要的精确主机或有明确官方依据的范围纳入，不以整家 CDN / 云平台 / ASN 兜底。
- **Google AI**：只明确选入 Gemini、AI Studio、Code Assist、NotebookLM、Flow、Jules、Opal、Antigravity 等 Google AI 产品及其专用后端；电脑端另有下表中的两个静态资源主机例外。Google 通用登录、头像、Play、Gmail、Drive、YouTube、Google Maps 继续按照原 Johnshall 分流。官方防火墙允许清单不等于独占 AI 域名清单。
- **不改 Johnshall 最终策略**：Shadowrocket 末尾为 `FINAL,direct`，v2rayN 最后一条路由同样为 `direct`，因此「未知服务域名也绝不直连」不是订阅具备的能力。账号安全、地区合规与真实出口隐私是不同概念。

## 静态核对（仓库内的自动化测试）

- Claude Code 的既有可选错误上报主机使用 **精确** `browser-intake-us5-datadoghq.com`，不得放宽为 `datadoghq.com` 整站。
- Shadowrocket 中该主机应命中 [节点设置](../config/user-settings.json) 的 `openai_node_name` 并使用 `force-remote-dns`。
- v2rayN 应有 `full:browser-intake-us5-datadoghq.com`，单节点版为 `proxy`，双节点版为 AI 节点完整备注。
- 核对 OpenAI Voice 官方目的 IP、ChatGPT / Codex 域名和 Google AI 边界仍与对应已审核规则一致。
- 仅单节点和双节点进程版含 `BitBrowser.exe`。三个版本实际发布的 BitBrowser 域名数量以 [生成状态](../data/v2rayn-sources.json) 的 `bitbrowser_effective_domains` 为准。

## Gemini 加载不完整

| 用途 | 代表域名 | 普通浏览器使用双节点版 | 第 3 版已识别 BitBrowser 进程 |
|---|---|---|---|
| 主站与 Web 接口 | `gemini.google.com`、`geminiweb-pa.googleapis.com`、`geminiweb-pa.clients6.google.com` | AI | AI |
| 产品静态资源 | `gemini.gstatic.com` | AI | AI |
| 共享脚本、图标和字体 | `www.gstatic.com`、`fonts.gstatic.com` | AI | AI |
| 共享头像 | `lh3.googleusercontent.com` | 普通代理 | AI |
| 通用登录 | `accounts.google.com` | 普通代理 | AI |
| 启动前出口检测 | `ip-api.com`、`todetect.net` | AI | AI |

1. 在 Chrome 或 Edge 按 F12，打开「网络」，勾选「停用缓存」，刷新 Gemini。找最先失败的脚本或接口，记下域名、时间和错误。只看到广告或统计请求失败，不能据此认定页面故障。
2. 在 v2rayN 连接日志核对同一时刻的目标和出站。若这两个静态主机仍走普通代理，检查订阅版本及旧规则是否残留。若仅头像失败，检查普通节点。仅切换活动节点未必改变双节点版绑定的普通出口。
3. 需要临时通过 AI 节点访问整个页面时，可用第 3 版已确认命中进程规则的 BitBrowser 窗口。对比普通浏览器与 BitBrowser 访问 `www.google.com` 的实际出口。检测站和上述静态主机固定走 AI，无法证明进程识别成功。

[Google 的 Gemini 网络清单](https://knowledge.workspace.google.com/admin/generative-ai/gemini-app/gemini-app-firewall-settings)包含多产品共享主机。[公开页面请求记录](https://resilience.ocf.tw/web/gemini.google.com/)中可见 `www.gstatic.com` 上的 Gemini 脚本。域名规则无法区分同一主机上不同页面发起的 HTTPS 请求，因此其他页面对这两个精确主机的请求也会跟随 AI 出口。Shadowrocket 不含这两条例外。参考 [Chromium 的 Gemini 扩展清单](https://chromium.googlesource.com/chromium/src/+/HEAD/chrome/browser/resources/glic/extension/manifest.json)。

## iPhone / Shadowrocket 实际验收

1. 确认实际订阅为 `Shadowrocket_Johnshall_AI.conf`，路由模式采用该配置；代理节点名称必须与 `config/user-settings.json` 的备注完全相符。
2. 在连接日志中逐一核对 `chatgpt.com`、`api.openai.com`、`files.oaiusercontent.com`、`claude.ai`、`api.anthropic.com`、`platform.claude.com`、`gemini.google.com` 是否命中 **AI 专用节点**。可选遥测域名没有实际请求时不必人为触发。
3. 核对普通 `mail.google.com`、`drive.google.com` 等未进入 *AI 专用层*；它们是否走普通代理节点或直连由 Johnshall 自身决定。
4. 检查实际连接记录中的 DNS、IPv4/IPv6、UDP、WebSocket 路径及真实节点出口。对 Voice 的 UDP 3478 使用官方目的 IP 规则核查，不使用全网 UDP 3478 通配规则。
5. **故障验收**：在可控条件下使 AI 专用节点不可达，但保持客户端运行。测试关键 AI 请求是否失败，并从连接日志或网络抓包确定没有通过手机本机出口成功连接。随后恢复节点。仅看到 VPN 图标或「自动重连」不足以证明 Kill Switch；如果 iOS 上无法确认断线阻断，不能把当前分流配置视为零泄漏方案。

### Shadowrocket 加密 DNS

- 专属 OpenAI 域名优先远端解析：OpenAI 专用节点；
- Johnshall 原 Proxy 网站由配置中的常规代理节点访问，通常由该节点远端解析；
- DIRECT 使用 `https://dns.alidns.com/dns-query#no-h3` 本地加密解析；
- `fallback-dns-server` 使用阿里 AliDNS 与腾讯 DNSPod 两个加密 DoH 地址，按 Shadowrocket 支持的逗号分隔语法提供备用解析；两者均附加 `#no-h3`，并保持 `dns-fallback-system = false`，不回退系统 DNS；
- 小火箭本地需要解析代理类域名时，`dns-server` 使用 Google DoH，经 Johnshall 常规代理节点；
- `proxy-dns-server`（节点服务器域名启动解析）使用阿里 DoH，避免代理依赖循环。

`#no-h3` 仅禁用 DoH 的 HTTP/3 协议升级，**不关闭 HTTPS DNS 加密**。若要指定两个代理服务器自身使用 Google DNS，需要分别配置各自的 HY 服务端，单靠客户端文件做不到。

## Windows / v2rayN 实际验收

1. 单节点版导入 `v2rayN_Johnshall_AI.json` 为**自定义路由规则数组**，选择实际期望的活动节点；本 JSON 不携带服务器信息，也不指定 AI 专用节点。
2. 检查 TUN 与系统代理捕获方式、DNS 与 IPv6，确认应用 / CLI / 子进程确实被路由。Windows 上的 `BitBrowser.exe` 进程匹配依赖实际内核及进程识别能力；不要添加通用 `chrome.exe`、`node.exe` 或 `firefox.exe`。
3. 单节点版核对 `api.anthropic.com`、`claude.ai`、`chatgpt.com`、`api.openai.com` 的有效规则为 `proxy`；确认实际选中的代理出口，不要把 JSON 的 `proxy` 标签当成已经选择 AI 专用节点的证明。
4. Claude Code 支持 `HTTP_PROXY` / `HTTPS_PROXY`，但**不直接支持 SOCKS 代理**。检查启动时的环境变量和 `NO_PROXY`；后台 agent 的代理环境应通过用户级或托管设置继承，而不能只依赖某次 shell 的临时变量。不要把密码写入仓库。参考 [Claude Code 官方网络配置](https://code.claude.com/docs/en/network-config)。
5. **故障验收**：停用实际代理节点（保留 TUN / 进程捕获），核对关键 AI 请求不能回落到 Windows 本地直连；必要时在 Windows 防火墙设置按程序阻断直连，但先确认不会造成 v2rayN 内核路由环路或阻断代理本身。检查主进程、后台 agent、DNS 和 IPv6，避免只看浏览器出口检测网站。

### v2rayN 7.23.4 双节点与核心选择

双节点路由的 `outboundTag` 直接填写完整节点备注，不加 `remark:` 前缀。不要把节点命名为 `proxy`、`direct` 或 `block`。规则标题里的 `/ proxy` 只标记原策略。

**VLESS + Hysteria2**　在 7.23.4 中，普通代理节点 VLESS（WS + TLS）和 AI 专用节点 Hysteria2 建议都选 `sing_box`，检查单节点 Core 覆盖设置，使用规则分流。这样切换活动节点仍使用同一种路由核心。路由 JSON 无法逐条指定不同核心。Xray 26.6.1 在此组合中拒绝启用了 `allowInsecure` 的出站，WS 弃用提示本身不会造成这次启动失败。优先使用可验证的服务端证书或经核实的证书固定值，跳过验证会失去对端身份保障。第 4 版不需要为识别进程开启 TUN，仍需保证请求交给核心且能识别目标域名。BitBrowser 自带的独立代理可能改变核心看到的目的地。

**7.23.4 的回退风险**　有效绑定下，切换兼容的活动节点不会替换两条固定出站。找不到备注、节点校验失败或协议不兼容时可能回退到当前 `proxy`，没有自动封锁保证。重名只取数据库首个匹配项，无确定排序。节点订阅更新后，改名可能失配，同名换服务器则会跟随新记录。每次更新节点、切换核心后都应复核。单纯网络断连与配置失配是两种故障，不能据此推断断线时会自动改走某条线路。未捕获流量及未匹配流量仍可能直连。

两个出站都必须能由活动配置选用的路由核心生成。[7.23.4 协议表](https://github.com/2dust/v2rayN/blob/7.23.4/v2rayN/ServiceLib/Global.cs) 中 Xray 与 sing-box 均列出 VMess、VLESS、Shadowsocks、Trojan、Hysteria2、WireGuard、SOCKS 和 HTTP。TUIC、AnyTLS、Naive 只列在 sing-box 一侧。可在同一核心支持范围内混用，还须通过具体传输、加密和核心版本校验。使用 sing-box TUN 前置不代表后面的 Xray 自动支持 sing-box 专属协议。参见[版本记录](https://github.com/2dust/v2rayN/releases/tag/7.23.4)、[URL 导入](https://github.com/2dust/v2rayN/blob/7.23.4/v2rayN/ServiceLib/ViewModels/RoutingRuleSettingViewModel.cs)、[备注查询](https://github.com/2dust/v2rayN/blob/7.23.4/v2rayN/ServiceLib/Manager/AppManager.cs)和[出站构建](https://github.com/2dust/v2rayN/blob/7.23.4/v2rayN/ServiceLib/Handler/Builder/CoreConfigContextBuilder.cs)。

### 自定义域名验收

在 [自定义清单](../config/custom-proxy.rules) 的两个区分别选择一个未被内置业务覆盖的主机。核对小火箭与 v2rayN 双节点分别命中自己的普通或 AI 节点备注，单节点均命中活动节点。精确写法应保留兄弟域原分流。另测 `+.` 覆盖根域及多级子域、`*.` 排除根域，检查相似后缀不误命中，更具体的跨区例外优先，已拦截的广告子域仍被拦截。若更换节点，只改对应的角色备注并重新导入。若命中情况与预期不同，检查广告、内置业务、BitBrowser 进程和 Actions 摘要中的跳过数。

### Windows 双节点额外验收

1. 参照 [README](../README.md) 导入双节点版。选用与两条固定线路不同的活动节点，重载后检查生成的出站与路由。分别切换两次活动节点，用新连接验证 ChatGPT、Codex、Claude Code、Gemini、Voice 官方目的地址和 BitBrowser 域名始终使用 AI 出口。用普通浏览器验证 t.me 及 Gmail 仍遵循普通层，广告被拦截，回环和国内直连样本不变。
2. 分别验证系统代理和 TUN。用 BitBrowser 专属进程和普通浏览器访问同一国内站点，结合进程名、命中规则与实际出口判断。进程版在成功识别进程时应走 AI 专用节点，域名版应与普通浏览器一致。不能只看 IP 检测站，因为部分检测域名本身就在 BitBrowser 审核层。
3. 在测试规则集配合模拟节点验证缺失、改名、重名、同名替换、切换不同核心及保持节点定义但断开服务器。观察警告与出口，出现活动节点回退时停止使用该绑定，修复备注或协议后重新加载。不要在故障试验时发送真实账号请求。

### 7.23.4 云端核验范围

使用官方 Linux 包的 ServiceLib、临时 SQLite 节点库和本地 HTTP 规则地址调用 URL 导入，逐条核对标签并生成 Xray 和 sing-box 配置。用本机 SOCKS 测试端点检查 Xray 路由。缺失或改名会回退到活动代理，重名测试取首条，同名替换后会重绑。

在隔离的 Linux 虚拟机运行 sing-box 1.13.21，使用本地 Hysteria2 与 VLESS WS TLS 测试服务标记两条线路。域名版分别以两节点为活动节点，通过普通 SOCKS、名为 BitBrowser.exe 的测试进程和 HTTP CONNECT 各发起 13 次请求，共 78 次。Google、Gmail、t.me、api.ipify.org 走普通代理节点，ChatGPT、Claude、Gemini、bitbrowser.cn、ip-api.com 和 Voice 样本 IP 的 TCP 连接走 AI 专用节点。回环直连，ad.12306.cn 和 r.openai.com 均被拒绝。进程版对照中模拟 BitBrowser 访问 Google 走 AI 专用节点。

以上为本地线路标记。Windows GUI、真实 TUN、实际 BitBrowser 进程捕获、DNS、IPv6、UDP 语音、远端出口及断线防泄漏仍需实机验收。

## 验收结果说明

- **订阅生成测试通过 ≠ 实机无泄漏**。GitHub Actions 没有你的手机、Windows、代理节点和网络环境，无法自动测试断网时的真实行为。
- 任何新的官方主机都要先核实来源、精确作用域和两端是否等价；若尚未验证，就进入人工待审核，不自动扩大 Google / Datadog / Cloudflare 等整站。
- 代理出口和账号地区政策是两回事；网络分流不能保证账号不会受到服务商地区或风控规则影响。
