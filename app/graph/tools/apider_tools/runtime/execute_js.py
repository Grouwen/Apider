from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool(
    "execute_js",
    description="""
    Execute browser JavaScript. Best practice: wrap in IIFE (function(){...})() with try-catch
for safety. Use ONLY browser APIs (document, window, DOM). NO Node.js APIs (fs, require,
process). Example: (function(){try{const el=document.querySelector('#id');return el?
el.value:'not found'}catch(e){return 'Error: '+e.message}})()
Avoid comments. Use for hover, drag, zoom, custom selectors, extract/filter links, or
analysing page structure. IMPORTANT: Shadow DOM elements with [index] markers can be
clicked directly with click(index) — do NOT use evaluate() to click them... Limit output size.""",
    extras={"is_core": True},
)
async def execute_js(
    js_code: Annotated[str, Field(description="要执行的js代码")],
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    js_result = await browser_oper.runtime.execute_js(js_code)
    return ToolResult.ok([js_result], "执行js成功")
