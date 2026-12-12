from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool("get_cookie", description="获取cookie")
async def get_cookie(
    domain: Annotated[str, Field(description="要过滤的网站domain，不填则返回全部")] = "",
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    cookies = await browser_oper.network.get_cookie()

    if not cookies:
        return ToolResult.error("获取cookie失败", "cookie为空")

    if not domain:
        return ToolResult.ok(cookies, "获取cookie成功")

    filtered_cookie = [
        item for item in cookies if domain in item.get("domain", "")
    ]
    return ToolResult.ok(filtered_cookie, "获取cookie成功")
