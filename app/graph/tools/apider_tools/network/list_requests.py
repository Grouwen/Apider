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
    results = {}
    for request in request_list:
        domain_and_filename = _extract_url_info(request.request.url)
        domain = domain_and_filename["target_domain"]
        filename = domain_and_filename["filename"]

        if domain not in results:
            results[domain] = {
                "total_count": 0,
                "requests": [],
            }
        results[domain]["total_count"] += 1
        results[domain]["requests"].append({
            "request_id": request.request_id,
            "filename": filename,
            "timestamp": request.timestamp,
            "method": request.request.method,
            "post_data": request.request.post_data[:post_data_limit] if request.request.post_data else None,
        })

    return ToolResult.ok(
        data=[results],
        summary="获取fetch/xhr请求列表成功,post_data最多显示400字符，需要详情，使用get_request_detail",
    )
