from typing import Annotated, Literal

import os
from urllib.parse import urlparse

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.domain.network_request import NetworkRequest
from app.graph.tools.base import ToolResult, format_numbered_lines
from app.graph.tools.tool_registry import ToolRegistry


def _format_initiator(request: NetworkRequest) -> str:
    frames = request.initiator.stack
    if not frames:
        return "<unknown>"

    parts = []
    for stack in frames:
        url = stack.script_id or ""
        if url:
            filename = os.path.splitext(os.path.basename(urlparse(url).path))[0]
        else:
            filename = "<unknown>"
        parts.append(f"{filename}:{stack.line_number + 1}:{stack.column_number}")

    return " < ".join(parts)


def _handle_request(request: NetworkRequest) -> str:
    req = request.request
    lines = [
        f"[Request {request.request_id}] {req.method} {req.url} ({request.type})",
        f"Initiator: {_format_initiator(request)}",
        "Headers:",
    ]
    for name, value in req.headers.items():
        lines.append(f"  {name}: {value}")

    if req.post_data:
        lines.append("Post Data:")
        lines.append(f"  {req.post_data}")

    return "\n".join(lines)


@ToolRegistry.register
@tool(
    "operate_requests",
    description=(
        "查看单个 fetch/xhr 请求的详情或响应体。"
        "type=detail 返回请求详情（URL、请求头、post_data、调用栈 Initiator，可用于锁定 js，格式 script_id:line:column）；"
        "type=response 返回响应体内容"
    ),
    extras={"is_core": True},
)
async def operate_requests(
    request_id: Annotated[str, Field(description="要查看的请求的request_id")],
    type: Annotated[Literal["detail", "response"], Field(description='查看内容："detail" 或 "response"')],
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    if type == "detail":
        return await _detail_impl(request_id, browser_oper)
    return await _response_impl(request_id, browser_oper)


async def _detail_impl(request_id: str, browser_oper: BrowserOper) -> ToolResult:
    try:
        request_list = await browser_oper.network.get_request_list()
        for request in request_list:
            if request.request_id == request_id:
                detail_text = _handle_request(request)
                return ToolResult.ok(
                    data=detail_text,
                    summary=f"获取request_id:{request_id} 请求详细信息成功。下一步优先分析initiator中的代码。initiator返回格式：script_id:line:column；压缩脚本请先用 deobfuscate_js 可读化后再阅读",
                )

        return ToolResult.error(
            f"获取request_id:{request_id} 请求详细信息失败",
            error_msg="请求详细信息为空",
        )
    except Exception as e:
        return ToolResult.error(
            f"获取request_id:{request_id} 请求详细信息失败：{request_id}",
            error_msg=str(e),
        )


async def _response_impl(request_id: str, browser_oper: BrowserOper) -> ToolResult:
    try:
        response = await browser_oper.network.get_response_by_request_id(request_id)
        if not response:
            return ToolResult.error(
                f"获取request_id:{request_id} 请求的响应信息失败",
                "响应信息为空",
            )

        resp = response.response
        # body 全量返回；过大时由统一的落盘机制处理（agent_space/ + read_tool_result）
        body = (response.response_result.body if response.response_result else "")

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
