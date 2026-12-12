from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool("click_dom", description="根据ref点击对应元素")
async def click_dom(
    ref: Annotated[str, Field(description="要输入的元素ref")],
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    try:
        await browser_oper.dom.click(ref)
        return ToolResult.ok(None, f"点击ref={ref}的元素成功")
    except Exception as e:
        return ToolResult.error(f"点击ref={ref}的元素失败", str(e))
