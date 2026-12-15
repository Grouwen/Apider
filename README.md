# Apider

> 基于 LLM Agent 的 JavaScript 逆向分析助手：让大模型像安全研究员一样，自主完成「抓包 → 定位加密代码 → 动态取证 → 算法还原」的完整逆向分析流程。

[![Python](https://img.shields.io/badge/python-%3E%3D3.12-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

## 项目简介

传统的 JS 逆向分析依赖人工在 DevTools 中反复打断点、翻调用栈、跟值，过程繁琐且高度依赖经验。Apider 将这一流程交给 LLM Agent 自主完成：

1. 通过 **Chrome DevTools Protocol (CDP)** 采集网络请求、脚本源码等静态证据；
2. 利用 **Babel AST 解析**（Node.js）在压缩混淆后的 JS 中精确定位目标函数；
3. 通过 **Logpoint（日志断点）与运行时 Hook** 获取闭包变量、函数输入输出等动态证据；
4. 基于「已观察 / 推测 / 已验证」三级证据分级，输出可回查、可复现的分析结论。

只需一句自然语言指令，例如：

```
分析这个页面数据加载逻辑 https://spa2.scrape.center/，不用在 python 中验证，只需要告诉我加密逻辑即可
```

Agent 会自主规划分析路径，调用工具收集证据，最终给出接口参数来源、构造过程、加密算法及编码顺序的完整说明。

## 核心特性

- **ReAct 式 Agent 架构**：基于 LangGraph 状态图实现 `LLM 决策 → 工具执行 → 证据回传 → 再决策` 的循环，支持 interrupt 人机交互（Agent 可通过 `ask_user` 工具向用户提问并等待回答；达到工具次数上限时可确认追加，或让模型总结当前进展后结束）
- **静态 + 动态结合的分析工具链**：封装 CDP Network / Debugger / Runtime 三大域，提供 15+ 个分析工具
- **AST 函数级定位**：基于 Babel（Node.js）解析 JS 语法树，按关键词定位函数源码与行列号，避免全文读取大 bundle；`deobfuscate_js` 可把压缩成一行的脚本可读化（格式化、常量折叠、字面量还原）
- **全量记忆 + 上下文压缩**：完整聊天记录（含最终回复）随每轮请求发给 LLM；上下文 token 占用达到 LLM 上下文窗口的 70% 时触发 LLM 摘要压缩（压缩窗口外的旧记录，保留最近 N 个往返，默认 50 可配），支撑 30+ 轮长链路分析
- **证据分级 Prompt 工程**：System Prompt 强制区分「已观察 / 推测 / 已验证」，杜绝模型把猜测写成事实
- **技能渐进披露**：完整分析方法论放在 `skills/` 下的 Markdown 技能文档里（agent-skill 结构），系统提示词只保留索引与速览，Agent 按阶段用 `read_skill` 按需读取，降低常驻 token 占用
- **噪声过滤**：内置请求噪声匹配规则（埋点上报、静态资源、第三方统计域名等），让 Agent 聚焦业务请求

## 系统架构

```
用户指令
   │
   ▼
┌─────────────────── LangGraph StateGraph ───────────────────┐
│                                                            │
│   ┌──────────────┐   有 tool_calls   ┌──────────────┐      │
│   │ node_call_   │ ────────────────▶ │ node_tool_   │      │
│   │ agent (LLM)  │                   │ run (工具执行)│      │
│   └──────▲───────┘                   └──────┬───────┘      │
│          │                                  │              │
│          │                          ┌───────▼───────┐      │
│          │                          │ node_compress_│      │
│          │                          │ memory(超阈值  │      │
│          │                          │ 则 LLM 压缩)   │      │
│          │                          └───────┬───────┘      │
│          │                          ┌───────▼───────┐      │
│          └───────────────────────── │ node_after_   │      │
│              未达最大工具次数        │ one_act(计数) │      │
│                                     └───────────────┘      │
└────────────────────────────────────────────────────────────┘
                            │
                            ▼
              ┌────── ToolRegistry（工具注册表）──────┐
              │  network │ debug │ dom │ runtime     │
              └──────────────────┬────────────────────┘
                                 ▼
              BrowserOper（CDP 封装：Network/Debugger/Runtime）
                                 ▼
                   Playwright + Chromium (CDP Session)
```

## 工具列表

默认向 LLM 绑定 **13 个核心工具（10 个核心分析工具 + `tool_search` + `ask_user` + `read_skill`）**，其余扩展工具可通过 `tool_search`（基于 OpenAI 兼容格式的 Embedding 模型向量检索）按需检索并动态挂载：

### 核心工具（默认加载，共 13 个）

| 分类 | 工具 | 说明 |
|---|---|---|
| dom | `open_url` | 打开目标网站地址 |
| network | `list_requests_or_scripts` | 列出捕获的网络请求或页面 JS 脚本（type=requests / scripts） |
| network | `operate_requests` | 查看单个请求的详情（含调用栈）或响应体（type=detail / response） |
| normal | `operate_script` | 查看脚本元信息（type=detail）或按行区间读取脚本源码（type=code） |
| network | `search_js_by_keyword` | 在脚本中按关键词搜索 |
| runtime | `add_hook` | 对页面全局函数/对象方法注入 Hook |
| runtime | `get_hook_data` | 读取 Hook 捕获的输入输出 |
| runtime | `execute_js` | 在页面上下文执行 JS（用于只读查询与计算验证） |
| normal | `add_facts` | 记录已验证的关键事实与突破 |
| normal | `tool_search` | 基于 Embedding 向量检索并动态挂载扩展工具（挂载的扩展工具保留 3 轮用户提问，超期自动卸载；`read_tool_result` 不受此限制） |
| normal | `ask_user` | 向用户提问并等待回答（暂停图并保存 checkpoint，回答后恢复） |
| normal | `read_skill` | 读取 `skills/` 目录下的技能文档（只允许读 .md） |
| normal | `read_tool_result` | 分段或按关键词读取 `agent_space/` 下的大结果落盘文件（落盘时若未挂载会自动补挂） |

### 扩展工具（通过 `tool_search` 检索挂载）

| 分类 | 工具 | 说明 |
|---|---|---|
| network | `get_cookie` | 获取浏览器 Cookie（支持按域名过滤） |
| normal | `search_function_by_ast` | 基于 Babel AST 按关键词定位函数（名称、源码、行列号） |
| normal | `deobfuscate_js` | 把压缩成一行的 JS 可读化（格式化、常量折叠、字面量还原），结果落盘到 `agent_space/` |
| debug | `set_logpoint` | 在指定源码位置设置日志断点（常规脚本按 url，动态脚本按 script_id） |
| debug | `get_logpoint_data` | 读取日志断点捕获的数据 |
| dom | `get_aria_snapshot` / `click_dom` / `input_dom` / `scroll` | 浏览器 DOM 交互，用于触发目标行为 |

## 快速开始

### 环境要求

- Python >= 3.12
- [uv](https://docs.astral.sh/uv/)（推荐）或 pip
- Node.js 22.18+ 或 24.11+，以及 npm（仅 `search_function_by_ast`、`deobfuscate_js` 工具需要，用于解析 JS AST）

### 安装

```bash
git clone <your-repo-url>
cd apider

# 安装依赖
uv sync

# 安装 JS AST 解析依赖（search_function_by_ast、deobfuscate_js 工具需要）
cd js_ast && npm install && cd ..

# 安装浏览器
uv run playwright install chromium
```

### 配置

复制环境变量模板并填入模型配置（支持任意 OpenAI 兼容接口）：

```bash
cp .env-example .env
```

```ini
# .env
# 主分析模型（建议使用工具调用能力强的模型）
MODEL_LLM_MODEL=gpt-4o
MODEL_LLM_API_KEY=sk-xxxx
MODEL_LLM_BASE_URL=https://api.openai.com/v1

# 记忆压缩模型（可使用更便宜的模型）
COMPRESS_MEMORY_MODEL_LLM_MODEL=gpt-4o-mini
COMPRESS_MEMORY_MODEL_LLM_API_KEY=sk-xxxx
COMPRESS_MEMORY_MODEL_LLM_BASE_URL=https://api.openai.com/v1

# 工具检索 Embedding 模型（仅支持 OpenAI 兼容格式 API）
EMBEDDING_MODEL_EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_MODEL_EMBEDDING_API_KEY=sk-xxxx
EMBEDDING_MODEL_EMBEDDING_BASE_URL=https://api.openai.com/v1
```
### 用户配置

你可以在 `/config/config.yaml` 中自定义配置：
```yaml
graph:
  llm:
    # LLM 上下文窗口大小（单位：token），当 token 占用达到该值的 70% 时触发记忆压缩
    context_size: 128000
  tool:
    # 最大调用工具次数
    tool_count: 30
    # 工具返回结果超过该字符数时自动落盘到根目录 agent_space/
    max_result_chars: 8000
```

### 运行

支持交互式多轮 CLI 对话与命令行单次调用，运行期间终端会实时展示工具调用（`工具名 -> 结果`）、记忆压缩提示以及每轮对话的 Token 消耗，完整 Agent 轨迹自动落盘至根目录 `logs/` 下：

```bash
# 进入交互式多轮 CLI 模式
uv run python -m app.main

# 单次执行指定分析指令
uv run python -m app.main "分析这个页面数据加载逻辑https://spa2.scrape.center/"

# 无头模式执行并在完成后继续交互
uv run python -m app.main -q "分析这个页面数据加载逻辑https://spa2.scrape.center/" --headless -i
```

## 项目结构

```
├── app/
│   ├── main.py                    # 入口：初始化 LLM / 浏览器 / 工具，运行 graph
│   ├── common/constants.py        # 常量：压缩阈值、噪声过滤规则等
│   ├── config/                    # 模型配置（pydantic-settings）
│   ├── core/browser/              # CDP 封装层：network / debug / dom / runtime
│   ├── domain/                    # 数据模型：请求、响应、脚本、断点数据
│   ├── graph/                     # LangGraph 状态图
│   │   ├── apider_graph.py        # 图定义与路由
│   │   ├── apider_state.py        # 状态定义（全量聊天记录、token 计数）
│   │   ├── nodes/                 # 节点：LLM 调用 / 工具执行 / 记忆压缩 / 计数与次数确认 / 进展总结
│   │   └── tools/                 # 工具注册表与 15+ 分析工具
│   ├── infrastructure/            # 浏览器与 LLM 初始化
│   └── util/                      # AST、提示词、token 计数等工具函数
├── js_ast/                        # JS AST 解析脚本及其 Node 依赖（search_function_by_ast、deobfuscate_js 使用）
├── prompts/                       # Jinja2 提示词模板
│   ├── apider_system_message.jinja2   # 系统提示词（工具使用 + 技能索引 + 核心原则速览）
│   ├── apider_user_message.jinja2
│   ├── apider_summarize_message.jinja2  # 达到工具次数上限且不再继续时，让模型总结进展的指令
│   └── compress_memory.jinja2         # 记忆压缩提示词
├── skills/                        # Agent 技能（每个子目录一个技能，入口 SKILL.md + references/ 详细文档）
│   └── web-api-reverse/           # Web 接口逆向方法论（系统提示词只留索引，正文按需 read_skill 读取）
├── pyproject.toml
└── uv.lock
```

## 关键设计

### 长短记忆与上下文压缩

逆向分析往往需要 20~30 轮工具调用，原始工具结果（网络报文、JS 源码）体积巨大。Apider 的记忆机制：

- **全量聊天记录（`long_memory_context_list`）**：所有工具往返与最终回复按序保存，每次请求全量发给 LLM；最终回复也写回，模型能看到自己上一轮给过什么
- **历史压缩摘要（`history_compress`）**：记录已确认的接口、参数与进度，注入系统提示词的「历史总结」小节

当上下文 token 占用（LLM 返回的 input_tokens 加本轮新增）达到 LLM 上下文窗口大小的 70% 时，由独立的压缩模型把**保留窗口之外**的旧记录摘要为结构化 JSON（保留最近 N 个往返，默认 50，在 `config/config.yaml` 的 `graph.memory.window_rounds` 配置），既控成本又保留可回查的证据链。上下文窗口大小在 `graph.llm.context_size` 中配置（默认 128000）。

### 证据分级

System Prompt 强制模型区分三类信息，防止「幻觉式逆向」：

| 级别 | 含义 |
|---|---|
| 已观察 | 工具实际返回的请求、源码、变量或调用记录 |
| 推测 | 根据现象提出、尚未充分确认的解释 |
| 已验证 | 具有明确验证过程和结果的结论 |

## 免责声明

本项目仅用于**安全研究与学习目的**，演示目标均为公开的爬虫练习站点。请勿将其用于对未经授权的网站进行数据抓取、绕过访问控制或其他违反目标网站服务条款与相关法律法规的行为。使用者需自行承担使用本工具产生的一切法律责任。

## License

[MIT](LICENSE)
