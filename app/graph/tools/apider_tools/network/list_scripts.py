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
    js_with_url_list = []
    dynamic_js_list = []
    for script in scripts_list:
        script_id = script.script_id
        if script.url.startswith("动态"):
            dynamic_js_list.append(script_id)
            continue
        js_with_url_list.append({
            script_id: script.url,
        })

    return ToolResult.ok(
        data=[{
            "normal_js_list": js_with_url_list,
            "dynamic_js_list": dynamic_js_list,
        }],
        summary="获取js列表成功，格式为{'scriptId':'url'}",
    )
