# Shadowrocket 与 v2rayN 分流订阅

AI 服务走专用节点，普通代理和直连沿用 Johnshall 规则。每天台北时间 **11:00** 自动检查更新。

## 选一份订阅

**电脑上希望 AI 和 BitBrowser 走专用节点，普通浏览器按网站分流，选第 3 版并开启 TUN。** 第 4 版只按目标分流，不识别浏览器进程。

| 版本 | 适用场景 | 订阅链接 |
|---|---|---|
| 1 · Shadowrocket 双节点 | 手机按业务分流，无 BitBrowser 专用规则 | [下载配置](https://raw.githubusercontent.com/rileyaaa/shadowrocket-openai-pac/main/Shadowrocket_Johnshall_AI.conf) |
| 2 · v2rayN 单节点 | 所有需要代理的流量都用当前活动节点 | [单节点 JSON](https://raw.githubusercontent.com/rileyaaa/shadowrocket-openai-pac/main/v2rayN_Johnshall_AI.json) |
| 3 · v2rayN 双节点进程版 | 识别到 BitBrowser 专属进程后，普通网站也走 AI 节点 | [进程版 JSON](https://raw.githubusercontent.com/rileyaaa/shadowrocket-openai-pac/main/v2rayN_Johnshall_AI_Dual.json) |
| 4 · v2rayN 双节点域名版 | BitBrowser 与普通浏览器按相同的域名和 IP 规则分流 | [域名版 JSON](https://raw.githubusercontent.com/rileyaaa/shadowrocket-openai-pac/main/v2rayN_Johnshall_AI_Dual_Domain.json) |

Muse（`muse.ai` 及其子域）通过 [自定义规则](config/custom-proxy.rules) 跟随 AI 节点。单节点版跟随活动节点。电脑端另将 Muse 的 WebSocket 主机 `hatch.metaaivm.com` 交给 AI 节点。其他 Meta 服务沿用原规则。

AI 规则覆盖 OpenAI、ChatGPT、Codex、官方 Voice 目的 IP，以及已审核的 Gemini、Claude 和 Claude Code。普通 Google 和 Gmail 沿用 Johnshall，命中进程规则时例外。未匹配流量最终直连。

三份 v2rayN 都优先保护本地和局域网、拦截命中的广告，并保留 [BitBrowser 业务与检测域名](data/bitbrowser_domains.txt)。**不要只用 `ip-api.com` 判断是否全局代理**，双节点版在任何浏览器访问它都会走 AI 节点。请对照 ChatGPT 和普通 Google 的连接日志。

### Gemini 只加载了部分内容

电脑双节点版将 `www.gstatic.com` 和 `fonts.gstatic.com` 的脚本、图标与字体交给 AI 节点，其他网站对这两个主机的请求也会走该节点。Google 登录和共享头像仍依赖普通代理。手机沿用原分流。详见[故障核对步骤](docs/ai-egress-validation.md#gemini-加载不完整)。

## 导入与更新

- **Shadowrocket**　在「配置」中通过 URL 下载第 1 版，选中配置，将全局路由设为「配置」。
- **v2rayN**　在「设置 → 路由设置」中新建规则集，把链接填入 Url，执行「从订阅 Url 中导入规则」，保存并设为活动路由。三版只选一份，更新时选择替换，避免追加到旧的兜底规则后。
- **进程匹配**　第 2、3 版需要按进程分流时，建议在 Windows 开启 TUN。第 4 版无需为识别进程开启 TUN。系统代理只覆盖使用它的请求，BitBrowser 自带代理可能改变核心看到的目标。

双节点版要求两个节点的备注各自唯一，与 [节点设置](config/user-settings.json) 完全一致。v2rayN 找不到节点或核心不兼容时可能回退到活动节点。VLESS（WS + TLS）搭配 Hysteria2 时，建议两者都选 `sing_box`。详见[核心设置与验证方法](docs/ai-egress-validation.md)。

## 更换节点

在 [config/user-settings.json](config/user-settings.json) 中直接替换对应字段的值，每个字段只写一次。换地区时无需改域名规则。只填节点备注，不填服务器地址、密码或订阅密钥。

| 节点角色 | Shadowrocket | v2rayN 双节点 |
|---|---|---|
| 普通代理 | `johnshall_proxy_node_name` | `v2rayn_proxy_node_name` |
| AI 专用 | `openai_node_name` | `v2rayn_ai_node_name` |

## 自定义代理域名

编辑 [config/custom-proxy.rules](config/custom-proxy.rules)。**整站走普通代理，直接在文件末尾加一行 `+.example.com`。** 如果其中一个主机要走 AI 节点，可以参考下面的写法。

```ini
[ai]
api.example.com

[proxy]
+.example.com
```

| 写法 | 匹配范围 |
|---|---|
| `example.com` | 仅该主机 |
| `+.example.com` | 该域名及所有层级子域 |
| `*.example.com` | 仅各级子域，不含根域 |

更具体的规则优先。上例中 `api.example.com` 走 AI，`example.com` 和 `www.example.com` 走普通代理。已有本地保护、广告和专用业务规则优先。`[ai-v2rayn]` 仅用于电脑端精确主机，不允许通配符和整站规则。单节点版各组都走活动节点。

修改配置并提交到 `main` 后，等 [Actions](https://github.com/rileyaaa/shadowrocket-openai-pac/actions/workflows/sync-upstream.yml) 发布成功，再刷新客户端订阅。不要直接修改生成文件。

## 维护与排查

日常只需维护[上游遗漏的补丁和个人例外](docs/maintenance.md#日常只维护差异)。同一服务已覆盖的补丁自动去重，关键入口缺失会阻止发布。上游普通代理规则和 AI 专用规则分别保留，按优先级命中。

[同步、审核和通知](docs/maintenance.md) · [客户端验收](docs/ai-egress-validation.md) · [域名与广告核查](docs/routing-audit-2026-12-25.md) · [来源与许可](NOTICE.md)
