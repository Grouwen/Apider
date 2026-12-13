from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool("open_url", description="打开网站地址", extras={"is_core": True})
async def open_url(
    url: Annotated[str, Field(description="要打开的url")],
    wait_for_load: Annotated[int, Field(description="等待所有请求加载完毕的等待时间，单位秒")] = 5,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    try:
        await browser_oper.dom.goto(url, wait_for_load=wait_for_load)
        return ToolResult.ok(
            None,
            f"成功打开：{url}。页面已跳转，之前的 request_id/script_id 已失效，请重新调用 list_requests / list_scripts 获取新ID。",
        )
    except Exception as e:
        return ToolResult.error(f"打开失败：{url}", error_msg=str(e))
