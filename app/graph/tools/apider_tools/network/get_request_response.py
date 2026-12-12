from dataclasses import asdict
from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult, format_numbered_lines
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool(
    "get_request_response",
    description="根据request_id获取fetch/xhr请求的响应信息",
    extras={"is_core": True},
)
async def get_request_response(
    request_id: Annotated[str, Field(description="要获取fetch/xhr请求响应的request_id")],
    max_response_result_chars: Annotated[int, Field(description="请求响应内容的最大字符数，默认1000")] = 1000,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    try:
        response = await browser_oper.network.get_response_by_request_id(request_id)
        if not response:
            return ToolResult.error(
                f"获取request_id:{request_id} 请求的响应信息失败",
                "响应信息为空",
            )

        resp = response.response
        body = (response.response_result.body if response.response_result else "")[:max_response_result_chars]

        lines = [
            f"[Response {response.requestId}] {resp.status} {resp.statusText} ({resp.mimeType})",
            f"URL: {resp.url}",
            "Headers:",
        ]
        for name, value in resp.headers.items():
            lines.append(f"  {name}: {value}")
        if body:
            lines.append("Body:")
            lines.append(format_numbered_lines(body, start_line=1))

        return ToolResult.ok(
            data="\n".join(lines),
            summary=f"获取request_id:{request_id} 请求的响应信息成功",
        )
    except Exception as e:
        return ToolResult.error(f"获取request_id:{request_id} 请求的响应信息失败：{request_id}", error_msg=str(e))
