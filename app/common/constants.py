from pathlib import Path
from typing import Final

# 提示词文件路径
PROMPT_FILE_PATH: Final[Path] = Path(__file__).parents[2] / "prompts"

# logpoint标识
LOGPOINT_TAG: Final[str] = "[CHAR_LOGPOINT]"

# 默认 LLM 上下文窗口大小（token）
DEFAULT_LLM_CONTEXT_SIZE: Final[int] = 128000

# 触发记忆压缩的上下文占用比例（70%）
COMPRESS_CONTEXT_RATIO: Final[float] = 0.7

# 噪声匹配
GENERIC_NOISE_PATTERNS: Final[tuple] = (
    # 1) 浏览器内部协议与动态内存协议 (过滤 data:image, blob 等，但保留 data:application/wasm 供后续解析)
    r'^(blob|about|javascript|view-source|chrome|devtools):',
    r'^data:(?!application/(wasm|json))',  # 负向预查：过滤 data:image, data:text 等，放行 wasm 和 json

    # 2) 动态脚本占位符 (eval / new Function 产生的匿名脚本)
    r'^VM\d+$',

    # 3) 静态资源后缀 (⚠️ 移除了 map，避免误杀 SourceMap 解析事件)
    r'\.(m4s|m3u8|mp4|webm|flv|ts|mov|avi|mkv'
    r'|mp3|m4a|aac|ogg|wav|flac|opus'
    r'|jpg|jpeg|png|gif|webp|avif|bmp|ico|svg'
    r'|woff2?|ttf|otf|eot'
    r'|zip|gz|tgz|rar|7z|tar'
    r'|wasm|exe|dmg|apk|cnf|conf)([?#]|$)',

    # 4) 通用埋点/上报端点命名
    r'/(collect|beacon|telemetry|metrics|heartbeat|tracks?|events?|logs?|batch|ping)([/?#]|$)',

    # 5) 第三方统计/监控域名
    r'^https?://[^/]*(google-analytics\.com|googletagmanager\.com|doubleclick\.net'
    r'|analytics\.google\.com|sentry\.(io|com)|bugsnag\.(io|com)|hotjar\.com'
    r'|clarity\.ms|mixpanel\.com|amplitude\.com|segment\.(io|com)|nr-data\.net'
    r'|datadoghq\.(com|eu)|fullstory\.com|logrocket\.(com|io)'
    r'|umeng\.com|cnzz\.com|51\.la|appsflyer\.com|adjust\.com|branch\.io'
    r'|sensorsdata\.cn|growingio\.com|hm\.baidu\.com|hmma\.baidu\.com'
    r'|matomo\.(io|cloud)|plausible\.io|posthog\.com)',

    # 6) 裸 IP 主机
    r'^https?://\d{1,3}(\.\d{1,3}){3}(:\d+)?/',
)

# 默认最大工具调用次数
MAX_TOOL_COUNT: Final[int] = 30

# 用户配置文件存放位置
USER_CONFIG_PATH: Final[Path]=Path(__file__).parents[2] / "config" / "config.yaml"

# 日志文件存放目录（根目录 logs/）
LOG_DIR_PATH: Final[Path] = Path(__file__).parents[2] / "logs"

# 大结果落盘目录（根目录 agent_space/）
AGENT_SPACE_DIR_PATH: Final[Path] = Path(__file__).parents[2] / "agent_space"

# 技能目录（根目录 skills/，read_skill 只允许读该目录下的 .md）
SKILLS_DIR_PATH: Final[Path] = Path(__file__).parents[2] / "skills"

# 工具返回结果触发落盘的默认最大字符数
DEFAULT_MAX_TOOL_RESULT_CHARS: Final[int] = 8000

# read_tool_result 单次读取最大字符数
MAX_READ_TOOL_RESULT_CHARS: Final[int] = 12000

# tool_search 挂载的扩展工具保留的轮数（按新的用户提问计，超过后自动卸载）
EXTENDED_TOOL_KEEP_TURNS: Final[int] = 3

# 压缩时的保留窗口（按"往返"计：一次往返 = assistant 带 tool_call 的消息 + 对应 tool 结果）。
# 发给 LLM 的始终是全量聊天记录；触发压缩时，窗口外的记录被整理成摘要、窗口内保留原样。
# 可在 config 的 graph.memory.window_rounds 覆盖
DEFAULT_MEMORY_WINDOW_ROUNDS: Final[int] = 50