from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult, format_numbered_lines
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool("get_logpoint_data", description="根据logpoint_uuid获取断点数据")
async def get_logpoint_data(
    logpoint_uuid: Annotated[str, Field(description="logpoint的uuid")],
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    logpoint_data = await browser_oper.debug.get_logpoint_data_by_uuid(logpoint_uuid)

    if not logpoint_data:
        return ToolResult.ok(None, summary=f"logpoint_uuid:{logpoint_uuid} 暂无断点捕获数据")

    lines = [f"[Logpoint {logpoint_uuid}] 共捕获 {len(logpoint_data)} 个变量"]
    for idx, data in enumerate(logpoint_data, start=1):
        if data.object_id:
            object_value = await browser_oper.debug.get_object_by_object_id(data.object_id)
            value_text = str(object_value)
        else:
            value_text = str(data.value)
        lines.append(f"{idx}| {data.var_name} ({data.type}) = {value_text}")

    return ToolResult.ok(
        data="\n".join(lines),
        summary=f"获取logpoint_uuid:{logpoint_uuid} 的数据成功",
    )
