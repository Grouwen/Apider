from typing import Annotated, Optional

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.common.constants import MAX_READ_TOOL_RESULT_CHARS
from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry
from app.util.agent_space_util import read_offloaded_file


@ToolRegistry.register
@tool(
    "read_tool_result",
    description=(
        "读取根目录 agent_space/ 下保存的大结果落盘文本文件（.txt）。"
        "支持按行号区间读取（start_line / end_line），或按 keyword 检索命中行（返回带 行号| 前缀的内容）。"
    ),
    extras={"is_core": True},
)
async def read_tool_result(
    file_name: Annotated[str, Field(description="落盘文件名或相对路径（如 20261212_xxx.txt 或 agent_space/20261212_xxx.txt）")],
    start_line: Annotated[int, Field(description="起始行号，从 1 开始，默认 1")] = 1,
    end_line: Annotated[Optional[int], Field(description="结束行号（含），不填则默认读取 start_line 起 100 行")] = None,
    keyword: Annotated[Optional[str], Field(description="可选：按关键词在落盘文件中搜索命中行（传入时忽略行号区间）")] = None,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    try:
        data = read_offloaded_file(
            file_name=file_name,
            start_line=start_line,
            end_line=end_line,
            keyword=keyword,
        )
        if keyword:
            summary = (
                f"在 {data['file_name']} 中检索 '{keyword}' 完成，共命中 {data['match_count']} 行"
                f"（文件共 {data['total_lines']} 行）"
            )
        else:
            summary = (
                f"读取 {data['file_name']} 成功（行 {data['start_line']}..{data['end_line']} / "
                f"共 {data['total_lines']} 行，has_more={data['has_more']}"
                + (f"，next_start_line={data['next_start_line']}" if data.get("next_start_line") else "")
                + "）"
            )
        content = data.get("content") or "（无命中内容）"
        return ToolResult.ok(
            data=content,
            summary=summary,
        )
    except Exception as e:
        return ToolResult.error(f"读取落盘文件失败（file_name={file_name}）", str(e))
