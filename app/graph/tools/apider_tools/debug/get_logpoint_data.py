from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool("get_logpoint_data", description="根据logpoint_uuid获取断点数据")
async def get_logpoint_data(
    logpoint_uuid: Annotated[str, Field(description="logpoint的uuid")],
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    logpoint_data = await browser_oper.debug.get_logpoint_data_by_uuid(logpoint_uuid)
    result = []
    for data in logpoint_data:
        if data.object_id:
            object_value = await browser_oper.debug.get_object_by_object_id(data.object_id)
            result.append({
                data.var_name: object_value,
            })
        else:
            result.append({
                data.var_name: data.value,
            })

    return ToolResult.ok(result, summary=f"获取logpoint_uuid:{logpoint_uuid} 的数据成功")
