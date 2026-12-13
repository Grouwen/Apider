from typing import Annotated, Dict, Any, Tuple
from urllib.parse import urlparse

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


def _split_url(url: str) -> Tuple[str, str]:
    """
    拆出域名（用作分组标题）和路径 + 查询串（用作每条请求的标识）
    """
    parsed = urlparse(url)
    target = parsed.path or "/"
    if parsed.query:
        target += f"?{parsed.query}"
    return parsed.netloc, target


@ToolRegistry.register
@tool("list_requests", description="获取所有fetch/xhr请求列表", extras={"is_core": True})
async def list_requests(
    post_data_limit: Annotated[int, Field(description="post_data数据最大显示字符数，默认400")] = 400,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    request_list = await browser_oper.network.get_request_list()

    grouped: Dict[str, Dict[str, Any]] = {}
    for request in request_list:
        domain, target = _split_url(request.request.url)

        group = grouped.setdefault(domain, {"count": 0, "lines": []})
        group["count"] += 1
        line = f"  - [{request.request_id}] {request.request.method} {target} | time={request.timestamp}"
        post_data = request.request.post_data
        if post_data:
            line += f" | post_data: {post_data[:post_data_limit]}"
        group["lines"].append(line)

    if not grouped:
        return ToolResult.error("获取fetch/xhr请求列表失败", "暂无捕获的fetch/xhr请求")

    sections = ["[所有请求已按域名分组，需要详情请用 get_request_detail]"]
    for domain, group in grouped.items():
        sections.append(f"[{domain}] (共 {group['count']} 条请求)")
        sections.extend(group["lines"])

    return ToolResult.ok(
        data="\n".join(sections),
        summary="获取fetch/xhr请求列表成功,post_data最多显示400字符",
    )
