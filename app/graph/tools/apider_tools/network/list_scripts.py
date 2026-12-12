from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool("list_scripts", description="获取所有js", extras={"is_core": True})
async def list_scripts(
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    scripts_list = await browser_oper.debug.get_scripts_list()

    normal_lines = []
    dynamic_ids = []
    for script in scripts_list:
        if script.url.startswith("动态"):
            dynamic_ids.append(script.script_id)
            continue
        normal_lines.append(f"  [{script.script_id}] {script.url}")

    if not normal_lines and not dynamic_ids:
        return ToolResult.error("获取js列表失败", "暂无已解析的js脚本")

    sections = []
    if normal_lines:
        sections.append("常规脚本 (normal_js_list):")
        sections.extend(normal_lines)
    if dynamic_ids:
        sections.append(f"动态脚本 (dynamic_js_list): {', '.join(dynamic_ids)}")

    return ToolResult.ok(
        data="\n".join(sections),
        summary="获取js列表成功，格式为 [script_id] url",
    )
