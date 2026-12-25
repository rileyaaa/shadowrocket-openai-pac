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
