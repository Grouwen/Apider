import re
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.common.constants import (
    AGENT_SPACE_DIR_PATH,
    DEFAULT_MAX_TOOL_RESULT_CHARS,
    MAX_READ_TOOL_RESULT_CHARS,
)
from app.graph.tools.base import ToolResult, format_numbered_lines


def _sanitize_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", name).strip("_") or "tool"


def serialize_tool_result(result: ToolResult) -> str:
    """落盘文件内容 = summary + 完整可视化文本"""
    if result.data:
        return f"{result.summary}\n{result.data}"
    return result.summary


def offload_large_tool_result(
    tool_name: str,
    call_id: str,
    result: ToolResult,
    max_chars: int = DEFAULT_MAX_TOOL_RESULT_CHARS,
    space_dir: Path = AGENT_SPACE_DIR_PATH,
) -> Optional[ToolResult]:
    """
    若工具返回的可视化文本超过 max_chars，则将完整文本落盘到根目录 agent_space/ 下（.txt），
    并返回一个精简后的 ToolResult（包含文件路径、总字符数、总行数和前 15 行预览）。
    未超过阈值或属于 read_tool_result 本身则返回 None。
    """
    if tool_name == "read_tool_result" or not result.success or not result.data:
        return None

    full_text = serialize_tool_result(result)
    if len(full_text) <= max_chars:
        return None

    space_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    safe_tool = _sanitize_name(tool_name)
    safe_call = _sanitize_name(call_id)[:12]
    filename = f"{timestamp}_{safe_tool}_{safe_call}.txt"
    file_path = space_dir / filename

    file_path.write_text(full_text, encoding="utf-8")
    total_lines = full_text.count("\n") + 1

    preview_lines = full_text.splitlines()[:15]
    preview = format_numbered_lines("\n".join(preview_lines), start_line=1)
    if total_lines > 15:
        preview += f"\n...（仅显示前 15 行，共 {total_lines} 行）"

    return ToolResult.ok(
        data=(
            f"file_name: {filename}\n"
            f"file_path: {file_path}\n"
            f"total_chars: {len(full_text)}\n"
            f"total_lines: {total_lines}\n"
            "预览（前 15 行）:\n"
            f"{preview}"
        ),
        summary=(
            f"{result.summary}（返回内容共 {len(full_text)} 字符 / {total_lines} 行，超过阈值 {max_chars}，"
            f"已完整落盘至 agent_space/{filename}，请调用 read_tool_result 按行号分段或按关键词读取）"
        ),
        extra={"offloaded_file": str(file_path)},
    )


def resolve_agent_space_file(
    file_name: str,
    space_dir: Path = AGENT_SPACE_DIR_PATH,
) -> Path:
    """
    安全解析 agent_space 目录下的目标文件，防止路径穿越
    """
    if not file_name or not file_name.strip():
        raise ValueError("file_name 不能为空")

    base_dir = space_dir.resolve()
    raw_path = Path(file_name.strip())
    if raw_path.is_absolute():
        candidate = raw_path.resolve()
    else:
        # 兼容传入 "agent_space/xxx.txt" 或仅传入 "xxx.txt"
        if raw_path.parts and raw_path.parts[0] == base_dir.name:
            candidate = (base_dir.parent / raw_path).resolve()
        else:
            candidate = (base_dir / raw_path).resolve()

    try:
        candidate.relative_to(base_dir)
    except ValueError as exc:
        raise ValueError(f"仅允许读取 agent_space 目录下的文件: {file_name}") from exc

    if not candidate.exists() or not candidate.is_file():
        raise FileNotFoundError(f"未找到落盘文件: {candidate.name}")

    return candidate


def read_offloaded_file(
    file_name: str,
    start_line: int = 1,
    end_line: Optional[int] = None,
    max_chars: int = MAX_READ_TOOL_RESULT_CHARS,
    keyword: Optional[str] = None,
    space_dir: Path = AGENT_SPACE_DIR_PATH,
) -> Dict[str, Any]:
    """
    读取 agent_space 下落盘的 .txt 文本文件：
    - 按行号区间读取（start_line / end_line），单次读取字符数受 max_chars 限制；
    - 或按关键词搜索，返回带 `行号| 内容` 的上下文行。
    """
    file_path = resolve_agent_space_file(file_name, space_dir=space_dir)
    text = file_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    total_lines = len(lines)
    total_chars = len(text)

    max_chars = max(1, min(int(max_chars), MAX_READ_TOOL_RESULT_CHARS))

    if keyword:
        pattern = re.compile(re.escape(keyword), re.IGNORECASE)
        result_lines: List[str] = []
        matched_count = 0
        for idx, line in enumerate(lines, start=1):
            if pattern.search(line):
                matched_count += 1
                # 超长命中行截断到 max_chars，避免单行占满预算
                trimmed = line[:max_chars]
                result_lines.append(f"{idx}| {trimmed}")
        return {
            "file_name": file_path.name,
            "total_lines": total_lines,
            "total_chars": total_chars,
            "keyword": keyword,
            "match_count": matched_count,
            "content": "\n".join(result_lines),
        }

    start_line = max(1, int(start_line))
    end_line = min(total_lines, int(end_line)) if end_line else min(total_lines, start_line + 99)
    if start_line > total_lines:
        raise ValueError(f"start_line({start_line}) 超出文件总行数({total_lines})")

    selected: List[str] = []
    used = 0
    truncated = False
    for line_no in range(start_line, end_line + 1):
        line_text = f"{line_no}| {lines[line_no - 1]}"
        if used + len(line_text) > max_chars:
            truncated = True
            break
        selected.append(line_text)
        used += len(line_text) + 1

    has_more = truncated or end_line < total_lines
    next_start = start_line + len(selected) if has_more else None

    return {
        "file_name": file_path.name,
        "total_lines": total_lines,
        "total_chars": total_chars,
        "start_line": start_line,
        "end_line": end_line,
        "has_more": has_more,
        "next_start_line": next_start,
        "content": "\n".join(selected),
    }
