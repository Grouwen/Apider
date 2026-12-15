from typing import Annotated, Dict, Any, Literal
from urllib.parse import urlparse

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


def _split_url(url: str) -> tuple[str, str]:
    """
    拆出域名（用作分组标题）和路径 + 查询串（用作每条请求的标识）
    """
    parsed = urlparse(url)
    target = parsed.path or "/"
    if parsed.query:
        target += f"?{parsed.query}"
    return parsed.netloc, target


@ToolRegistry.register
@tool(
    "list_requests_or_scripts",
    description=(
        "列出页面捕获的 fetch/xhr 网络请求，或页面加载的 JS 脚本。"
        "type=requests 返回请求列表（按域名分组，格式 [request_id] 方法 路径 | time | post_data）；"
        "type=scripts 返回脚本列表（格式 [script_id] url，动态脚本单独一行）。"
        "页面整页跳转或刷新后，旧 ID 全部作废，必须重新调用本工具获取新 ID"
    ),
    extras={"is_core": True},
)
async def list_requests_or_scripts(
    type: Annotated[Literal["requests", "scripts"], Field(description='要列出的内容："requests" 或 "scripts"')],
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    if type == "requests":
        return await _list_requests_impl(browser_oper)
    return await _list_scripts_impl(browser_oper)


async def _list_requests_impl(browser_oper: BrowserOper) -> ToolResult:
    request_list = await browser_oper.network.get_request_list()

    grouped: Dict[str, Dict[str, Any]] = {}
    for request in request_list:
        domain, target = _split_url(request.request.url)

        group = grouped.setdefault(domain, {"count": 0, "lines": []})
        group["count"] += 1
        line = f"  - [{request.request_id}] {request.request.method} {target} | time={request.timestamp}"
        post_data = request.request.post_data
        if post_data:
            # post_data 全量显示；整个列表过大时由统一的落盘机制处理
            line += f" | post_data: {post_data}"
        group["lines"].append(line)

    if not grouped:
        return ToolResult.error("获取fetch/xhr请求列表失败", "暂无捕获的fetch/xhr请求")

    sections = ["[所有请求已按域名分组，需要详情请用 operate_requests]"]
    for domain, group in grouped.items():
        sections.append(f"[{domain}] (共 {group['count']} 条请求)")
        sections.extend(group["lines"])

    return ToolResult.ok(
        data="\n".join(sections),
        summary="获取fetch/xhr请求列表成功",
    )


async def _list_scripts_impl(browser_oper: BrowserOper) -> ToolResult:
    scripts_list = await browser_oper.debug.get_scripts_list()

    normal_lines = []
    dynamic_ids = []
    for script in scripts_list:
        if script.url.startswith("动态"):
            dynamic_ids.append(script.script_id)
            continue
        normal_lines.append(f"  [{script.script_id}] {script.url}")

    if not normal_lines and not dynamic_ids:
        return ToolResult.error("获取js列表失败", "暂无已解析的js脚本")

    sections = []
    if normal_lines:
        sections.append("常规脚本 (normal_js_list):")
        sections.extend(normal_lines)
    if dynamic_ids:
        sections.append(f"动态脚本 (dynamic_js_list): {', '.join(dynamic_ids)}")

    return ToolResult.ok(
        data="\n".join(sections),
        summary="获取js列表成功，格式为 [script_id] url",
    )
