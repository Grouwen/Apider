from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult, format_numbered_lines
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool("get_hook_data", description="根据hook_uuid获取捕获的数据", extras={"is_core": True})
async def get_hook_data(
    hook_uuid: Annotated[str, Field(description="add_hook 返回的 hook_uuid")],
    mode: Annotated[str, Field(description="summary 或 raw，默认 summary")] = "summary",
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    records = await browser_oper.runtime.get_hook_data_by_id(hook_uuid)

    if not records:
        return ToolResult.ok(None, summary=f"hook_uuid:{hook_uuid} 暂无捕获记录")

    if mode == "summary":
        last = records[-1]
        data = "\n".join([
            f"hook_uuid: {hook_uuid}",
            f"call_count: {len(records)}",
            f"last_call_time: {last.get('timestamp')}",
            f"last_args_preview: {str(last.get('args', ''))[:200]}",
        ])
        return ToolResult.ok(
            data=data,
            summary=f"获取hook数据成功，hook_id:{hook_uuid} 共捕获 {len(records)} 次调用",
        )

    lines = [f"[Hook {hook_uuid}] 共 {len(records)} 条原始记录"]
    for idx, record in enumerate(records, start=1):
        lines.append(f"# {idx}")
        lines.append(format_numbered_lines(str(record), start_line=1))

    return ToolResult.ok(
        data="\n".join(lines),
        summary=f"返回 {len(records)} 条原始记录",
    )
