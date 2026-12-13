from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult, format_numbered_lines
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool(
    "execute_js",
    description="""
在当前页面的浏览器环境里执行一段 JS 并返回结果，用于只读查询与验证：读取 window 上的变量和配置、调用页面已有的函数做计算验证、查询 DOM 的文本和属性。
- 只能用浏览器 API（window、document 等），没有 Node.js API（fs、require、process）；支持 await，会等待 Promise 完成后再返回
- 必须用 IIFE 包裹并显式 return 一个对象，例：(() => { return { key: value }; })()
- 返回值需可序列化（字符串、数字、布尔、普通对象/数组）；函数、DOM 节点等无法返回，请改为返回它们的属性或文本
- 点击、输入、滚动等页面操作请使用 DOM 类工具（可经 tool_search 检索），不要用本工具模拟
- JS 抛错时本次执行记为失败，错误信息中带有错误消息""",
    extras={"is_core": True},
)
async def execute_js(
    js_code: Annotated[str, Field(description="要执行的js代码")],
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    resp = await browser_oper.runtime.execute_js(js_code)
    # cdp 返回的是 RemoteObject（{"result": {"type": ..., "value": ...}}），这里取出真正的 JS 返回值
    remote = resp.get("result") or {}
    js_result = remote.get("value", remote.get("unserializableValue"))

    # 页面内的报错会被 runtime.execute_js 的包装代码捕获成 {"__error": true, "message": ...}
    if isinstance(js_result, dict) and js_result.get("__error"):
        return ToolResult.error("执行js失败", str(js_result.get("message")))

    # 返回 null 时 value 为 None；没有 value 键说明是 undefined 等无法按值返回的类型
    if js_result is None:
        js_result = "null" if "value" in remote else f"<{remote.get('type', 'undefined')}>"
    if isinstance(js_result, dict):
        result_lines = [f"{key}: {value}" for key, value in js_result.items()]
    elif isinstance(js_result, str):
        result_lines = js_result.splitlines()
    else:
        result_lines = [str(js_result)]
    # 空对象、空字符串、函数/DOM 节点（cdp 一律返回空对象）没有内容行，显式打印出来避免看起来像没有结果
    if not result_lines:
        result_lines = [repr(js_result)]

    return ToolResult.ok(
        data=format_numbered_lines("\n".join(result_lines), start_line=1),
        summary="执行js成功",
    )
