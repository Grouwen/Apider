import os
from typing import Annotated, Dict, Any
from urllib.parse import urlparse

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


def _extract_url_info(url: str) -> Dict[str, Any]:
    """
    提取 URL 中的 target_domain 和 filename
    """
    parsed = urlparse(url)
    target_domain = parsed.netloc
    filename = os.path.basename(parsed.path)

    if not filename:
        path_parts = [p for p in parsed.path.split("/") if p]
        if path_parts:
            filename = path_parts[-1] + "/"
        else:
            filename = None

    return {
        "target_domain": target_domain,
        "filename": filename,
    }


@ToolRegistry.register
@tool("list_requests", description="获取所有fetch/xhr请求列表", extras={"is_core": True})
async def list_requests(
    post_data_limit: Annotated[int, Field(description="post_data数据最大显示字符数，默认400")] = 400,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    request_list = await browser_oper.network.get_request_list()

    grouped: Dict[str, Dict[str, Any]] = {}
    for request in request_list:
        domain_and_filename = _extract_url_info(request.request.url)
        domain = domain_and_filename["target_domain"]
        filename = domain_and_filename["filename"]

        group = grouped.setdefault(domain, {"count": 0, "lines": []})
        group["count"] += 1
        line = f"  - [{request.request_id}] {request.request.method} /{filename} | time={request.timestamp}"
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
