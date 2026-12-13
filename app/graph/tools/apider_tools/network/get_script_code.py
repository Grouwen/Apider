from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.common.constants import MAX_SCRIPT_CODE_CHARS
from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult, format_numbered_lines
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool("get_script_code", description="根据scriptId返回js源码", extras={"is_core": True})
async def get_script_code(
    script_id: Annotated[str, Field(description="要获取的js的script_id")],
    start_line: Annotated[int, Field(description="从源码的第几行开始返回")],
    start_column: Annotated[int, Field(description="从源码的第几列开始返回")],
    end_line: Annotated[int, Field(description="到源码的第几行结束返回")],
    end_column: Annotated[int, Field(description="到源码的第几列结束返回")],
    max_len: Annotated[int, Field(description=f"返回的最大字符数，默认5000，不能超过{MAX_SCRIPT_CODE_CHARS}")] = 5000,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    """
    根据script_id获取js源码，返回 `行号| 代码` 格式的可视化文本
    """
    try:
        if max_len > MAX_SCRIPT_CODE_CHARS:
            max_len = MAX_SCRIPT_CODE_CHARS

        # 脚本失效检查（页面已导航/刷新后旧 script_id 不再可用）
        if browser_oper.debug.is_script_stale(script_id):
            return ToolResult.error(
                f"获取script_id:{script_id}代码失败",
                "该script_id对应的脚本已失效（页面已刷新或跳转，旧script_id作废）。请重新调用 list_scripts 获取当前页面的新script_id，再用新script_id调用本工具。",
            )

        code_with_line = await browser_oper.debug.get_script_code_by_id(script_id)

        parts = []
        for item in code_with_line:
            line_no = item["line"]
            code = item["code"]

            if line_no < start_line or line_no > end_line:
                continue

            col_start = start_column if line_no == start_line else 0
            col_end = end_column if line_no == end_line else len(code)

            # 行号标注列区间，便于 LLM 后续按列读取
            prefix = ""
            if line_no == start_line and start_column > 0:
                prefix += f"[列 {start_column}..] "
            if line_no == end_line and end_column < len(code):
                prefix += f"[..列 {end_column}] "
            parts.append(prefix + code[col_start:col_end])

        result = "\n".join(parts)
        result = result[:max_len]

        if result:
            header = f"[script_id={script_id} | 行 {start_line}..{end_line}]"
            data = format_numbered_lines(result, start_line=start_line)
            return ToolResult.ok(
                data=f"{header}\n{data}",
                summary=f"获取js源码成功。最大字符数:{max_len}",
            )
        return ToolResult.error(
            f"获取script_id:{script_id}代码失败",
            f"该脚本共{len(code_with_line)}行，initiator 格式为 script_id:line:column，请按列区间取码，如 start_line=1,end_line=1, start_column=90500, end_column=91000",
        )
    except Exception as e:
        return ToolResult.error(f"获取script_id:{script_id}代码失败", str(e))
