from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult, format_numbered_lines
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool(
    "get_aria_snapshot",
    description="获取页面的可访问性树，用于操作网页，没有需要操作网页的需求不需要使用",
)
async def get_aria_snapshot(
    only_interaction: Annotated[bool, Field(description="是否只保留可交互的元素，默认True，强烈建议为True")] = True,
    yaml_schema: Annotated[bool, Field(description="是否使用yaml格式化输出，默认True，强烈建议为True，只有返回error格式化错误再改为False")] = True,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    try:
        aria_snapshot = await browser_oper.dom.get_accessibility_tree(only_interaction)
        if not aria_snapshot:
            return ToolResult.error("获取页面的可访问性树发生错误", "可访问性树为空")

        mode_text = "仅可交互元素" if only_interaction else "完整树"
        return ToolResult.ok(
            data=format_numbered_lines(aria_snapshot, start_line=1),
            summary=f"获取页面的可访问性树成功（{mode_text}）",
        )
    except Exception as e:
        return ToolResult.error("获取页面的可访问性树发生未知错误", str(e))
