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

    if domain:
        cookies = [item for item in cookies if domain in item.get("domain", "")]

    if not cookies:
        return ToolResult.error("获取cookie失败", f"未找到domain包含 '{domain}' 的cookie")

    lines = []
    for idx, item in enumerate(cookies, start=1):
        attrs = []
        if item.get("path"):
            attrs.append(f"path={item['path']}")
        if item.get("httpOnly"):
            attrs.append("httpOnly=True")
        if item.get("secure"):
            attrs.append("secure=True")
        if item.get("expires") is not None:
            attrs.append(f"expires={item['expires']}")
        attr_text = f" ({', '.join(attrs)})" if attrs else ""
        lines.append(f"{idx}| [{item.get('domain', '')}] {item.get('name', '')} = {item.get('value', '')}{attr_text}")

    return ToolResult.ok(
        data="\n".join(lines),
        summary=f"获取cookie成功，共 {len(lines)} 条",
    )
