from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool("input_dom", description="根据ref进行输入")
async def input_dom(
    ref: Annotated[str, Field(description="要输入的元素ref")],
    input: Annotated[str, Field(description="输入内容")],
    submit: Annotated[bool, Field(description="是否输入后按回车提交，默认False")] = False,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    try:
        await browser_oper.dom.input(ref, input)
        if submit:
            await browser_oper.dom.press(ref, "Enter")
        return ToolResult.ok(None, "向元素中输入成功")
    except Exception as e:
        return ToolResult.error(f"向元素中输入失败，ref={ref}", str(e))
