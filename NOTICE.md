# 上游规则授权和署名

本项目正式维护的 `Shadowrocket_Johnshall_AI.conf`、`v2rayN_Johnshall_AI.json`、`v2rayN_Johnshall_AI_Dual.json` 与 `v2rayN_Johnshall_AI_Dual_Domain.json` 均包含对 Johnshall 原始分流规则的转换、修改与再发布。旧版 `Shadowrocket_Johnshall_OpenAI.conf` 不再作为正式订阅交付。

- 上游项目：https://github.com/Johnshall/Shadowrocket-ADBlock-Rules-Forever
- 上游文件：https://github.com/Johnshall/Shadowrocket-ADBlock-Rules-Forever/blob/release/sr_top500_banlist_ad.conf
- 上游许可：Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)，https://creativecommons.org/licenses/by-sa/4.0/
- Shadowrocket：将上游 `Proxy` 指向设置的普通代理节点，增加 OpenAI、Gemini、Claude 专用路由、官方 Voice 目的 IP、手工兜底和 DNS 配置；保留原 URL Rewrite、MITM 和最终直连。
- v2rayN：按原语义转换支持的 Johnshall 路由，增加已审核的 AI 与 BitBrowser 层，双节点版按业务层绑定节点备注；广告规则使用 `block`、最终规则使用 `direct`。URL Rewrite 与 MITM 不属于 v2rayN 路由文件，不会转换。基于该上游修改并公开再发布的衍生配置应遵循 CC BY-SA 4.0 的署名及相同方式共享条件。

本说明不表示 Johnshall 原作者认可或支持本项目；项目中的独立构建脚本与测试文件不因本说明自动使用同一软件许可证。
