from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool("get_script_detail", description="根据scriptId返回js详情")
async def get_script_detail(
    script_id: Annotated[str, Field(description="要获取的js的script_id")],
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    """
    根据script_id获取js请求源信息
    """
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
