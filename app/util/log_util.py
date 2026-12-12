import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from app.common.constants import LOG_DIR_PATH
from app.graph.tools.base import ToolResult

_LOGGER_NAME = "apider.trajectory"
_current_log_file: Optional[Path] = None


def init_trajectory_logger(log_dir: Path = LOG_DIR_PATH) -> logging.Logger:
    """
    初始化 Agent 轨迹日志器，将完整运行轨迹落盘到根目录 logs/ 下
    """
    global _current_log_file
    logger = logging.getLogger(_LOGGER_NAME)
    if logger.handlers:
        return logger

    log_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    _current_log_file = log_dir / f"apider_{timestamp}.log"

    logger.setLevel(logging.INFO)
    logger.propagate = False

    file_handler = logging.FileHandler(_current_log_file, mode="a", encoding="utf-8")
    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


def get_trajectory_logger() -> logging.Logger:
    return init_trajectory_logger()


def get_current_log_file() -> Optional[Path]:
    if _current_log_file is None:
        init_trajectory_logger()
    return _current_log_file


def _to_json_str(data: Any) -> str:
    try:
        return json.dumps(data, ensure_ascii=False, default=str)
    except Exception:
        return str(data)


def log_trajectory(event: str, **payload: Any) -> None:
    """
    记录结构化 Agent 轨迹事件到 logs/ 文件中
    """
    logger = get_trajectory_logger()
    details = " | ".join(f"{k}={_to_json_str(v)}" for k, v in payload.items())
    if details:
        logger.info(f"[{event}] {details}")
    else:
        logger.info(f"[{event}]")


def cli_output(text: str) -> None:
    """
    统一的 CLI 终端输出入口
    """
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def cli_stream_chunk(text: str) -> None:
    """
    实时流式输出单个文本片段（不自动换行）
    """
    if text:
        sys.stdout.write(text)
        sys.stdout.flush()


def cli_show_tool_call(tool_name: str, result: ToolResult) -> None:
    """
    在 CLI 终端显示工具调用过程：调用工具名 + 结果
    """
    if result.success:
        result_text = result.summary
    else:
        result_text = f"{result.summary} (错误: {result.error_msg})" if result.error_msg else result.summary
    cli_output(f"[Tool] {tool_name} -> {result_text}")


def cli_show_compress_start(current_tokens: int, llm_context_size: int, threshold_tokens: int) -> None:
    """
    当开始压缩记忆时在 CLI 终端提示
    """
    cli_output(
        f"[Memory] 上下文 token ({current_tokens}/{llm_context_size}) 已达 70% 阈值 ({threshold_tokens})，开始压缩记忆..."
    )


def cli_show_final_response(content: str, round_tokens: int, total_tokens: int) -> None:
    """
    在一轮用户对话结束、AI 返回最终回复时，显示回复内容与本轮 token 用量
    """
    if content:
        cli_output(f"\n{content}")
    cli_output(f"\n[Token] 本轮消耗: {round_tokens} tokens | 累计消耗: {total_tokens} tokens")
