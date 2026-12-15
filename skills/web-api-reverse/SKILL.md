---
name: web-api-reverse
description: 通用 Web 接口与 JS 加密逆向的分析方法论：启动 Checklist、双轨分析流程（白盒/黑盒）、熔断与切换、事实写回（add_facts）、Early Stop 与交付报告、禁止事项。做接口加密分析、签名参数还原时读取。
---

# Web 接口逆向分析

本技能是完整的分析方法论守则。**按当前阶段读取对应文件，一次只读当前需要的，读过的不要重读**：

| 阶段 / 情形 | 读取 |
|---|---|
| 首次调用任何工具前（整个会话只执行一次） | `references/startup-checklist.md` |
| 锁定目标请求后，选择路径并执行分析 | `references/analysis-workflow.md` |
| 搜索无果、代码压缩混淆、停滞不前 | `references/switching-and-stuck.md` |
| 出现重大突破（B1–B6），或准备停止分析、输出报告 | `references/facts-and-stop.md` |
| 每次工具调用前的禁令对照 | `references/prohibitions.md` |

规则：

- 上下文压缩恢复后（系统提示词出现「## 历史总结」小节）禁止重读本技能的任何文件（恢复协议见系统提示词）。
- 本技能文件只是文档：按其中的流程调用真正的分析工具，不要把读取文件本身当成分析步骤。
