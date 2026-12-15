from typing import Annotated, Literal

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult, format_numbered_lines
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool(
    "operate_script",
    description=(
        "查看单个 js 脚本（原始脚本）的元信息，或按行区间读取其源码。"
        "type=detail 返回脚本元信息（url、执行上下文、是否 module、sourceMap 等）；"
        "type=code 按行区间返回源码（`行号| 代码`，只支持按行读取，没有列参数）。"
        "注意：读取的是原始 script——压缩脚本一整行就是全部源码，压缩/混淆的脚本请先用 deobfuscate_js 可读化后再阅读"
    ),
    extras={"is_core": True},
)
async def operate_script(
    script_id: Annotated[str, Field(description="要操作的js的script_id")],
    type: Annotated[Literal["code", "detail"], Field(description='操作类型："code"（按行读源码）或 "detail"（元信息）')],
    start_line: Annotated[int, Field(description="type=code 时必填：从源码的第几行开始返回（1 起始）")] = 1,
    end_line: Annotated[int, Field(description="type=code 时必填：到源码的第几行结束返回（含）")] = 0,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    # 脚本失效检查（页面已导航/刷新后旧 script_id 不再可用），两种操作都依赖有效脚本
    if browser_oper.debug.is_script_stale(script_id):
        return ToolResult.error(
            f"operate_script script_id:{script_id} type={type} 失败",
            "该script_id对应的脚本已失效（页面已刷新或跳转，旧script_id作废）。请重新调用 list_requests_or_scripts(type='scripts') 获取当前页面的新script_id，再用新script_id调用本工具。",
        )

    if type == "detail":
        return await _detail_impl(script_id, browser_oper)
    return await _code_impl(script_id, start_line, end_line, browser_oper)


async def _detail_impl(script_id: str, browser_oper: BrowserOper) -> ToolResult:
    try:
        scripts_list = await browser_oper.debug.get_scripts_list()
        for script in scripts_list:
            if script.script_id == script_id:
                detail_text = "\n".join([
                    f"script_id: {script.script_id}",
                    f"url: {script.url}",
                    f"execution_context_id: {script.execution_context_id}",
                    f"is_module: {script.is_module}",
                    f"source_map_url: {script.source_map_url}",
                ])
                return ToolResult.ok(
                    data=detail_text,
                    summary=f"获取script_id:{script_id} js详情成功",
                )
        return ToolResult.error(f"获取script_id:{script_id}详情失败", "js详情为空")
    except Exception as e:
        return ToolResult.error(f"获取script_id:{script_id}详情失败", str(e))


async def _code_impl(script_id: str, start_line: int, end_line: int, browser_oper: BrowserOper) -> ToolResult:
    if end_line < start_line:
        return ToolResult.error(
            f"operate_script script_id:{script_id} type=code 失败",
            f"end_line({end_line}) 不能小于 start_line({start_line})。",
        )
    try:
        code_with_line = await browser_oper.debug.get_script_code_by_id(script_id)

        parts = []
        for item in code_with_line:
            line_no = item["line"]
            if line_no < start_line or line_no > end_line:
                continue
            parts.append(item["code"])

        result = "\n".join(parts)

        if result:
            header = f"[script_id={script_id} | 行 {start_line}..{end_line}]"
            data = format_numbered_lines(result, start_line=start_line)
            # 全量返回；过大时由统一的落盘机制处理（agent_space/ + read_tool_result）
            return ToolResult.ok(
                data=f"{header}\n{data}",
                summary="获取js源码成功",
            )
        total_lines = len(code_with_line)
        hint = f"该脚本共 {total_lines} 行，请给出 1..{total_lines} 之间的行区间。"
        if total_lines == 1:
            hint += "该脚本只有 1 行（可能是压缩脚本）：本工具按行读取会把整行全部返回，如需格式化阅读请改用 deobfuscate_js 可读化。"
        return ToolResult.error(
            f"operate_script script_id:{script_id} type=code 失败",
            hint,
        )
    except Exception as e:
        return ToolResult.error(f"operate_script script_id:{script_id} type=code 失败", str(e))
