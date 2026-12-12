from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool("scroll", description="滚动页面")
async def scroll(
    scroll_x: Annotated[int, Field(description="滚动位置x轴，垂直向下滚动设为0即可")],
    scroll_y: Annotated[int, Field(description="滚动位置y轴")],
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    try:
        await browser_oper.dom.scroll(scroll_x, scroll_y)
        return ToolResult.ok(None, "滚动成功")
    except Exception as e:
        return ToolResult.error("滚动失败", str(e))
