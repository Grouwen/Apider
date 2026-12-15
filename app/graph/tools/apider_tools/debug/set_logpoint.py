import uuid
from typing import Annotated, List

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.common.constants import LOGPOINT_TAG
from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


def _explain_error(e: Exception) -> str:
    """把浏览器下断点时的两种常见报错翻译成处理说明"""
    message = str(e)
    if "Could not resolve breakpoint" in message:
        return "该位置无法设置断点：行号或列号超出了脚本范围，请核对后重试"
    if "already exists" in message:
        return ("该行列号已经设置过断点，浏览器不允许在同一位置重复设置。"
                "换一组监视变量时请把列号加 1：断点会落到其后最近的可断点处，实际位置相同")
    return message


@ToolRegistry.register
@tool(
    "set_logpoint",
    description=(
        "设置日志断点，在console中打印变量。url 与 script_id 二选一：常规脚本用 url；"
        "动态脚本（list_requests_or_scripts 的 type=scripts 里列在“动态脚本”一行、没有 url 的脚本）用 script_id。"
        "按 script_id 设置的断点在页面刷新或跳转后失效，不能与 reload 同时使用"
    ),
)
async def set_logpoint(
    line_number: Annotated[int, Field(description="设置logpoint的行数，从1开始")],
    watch_variables: Annotated[List[str], Field(description="要在断点中查看的变量名")],
    url: Annotated[str, Field(description="js文件的url；与 script_id 二选一")] = "",
    script_id: Annotated[str, Field(description="没有 url 的动态脚本的script_id；与 url 二选一")] = "",
    column_number: Annotated[int, Field(description="设置logpoint的列数，从0开始，默认0")] = 0,
    reload: Annotated[bool, Field(description="设置断点后是否需要刷新。用于获得初始化数据，默认False；按 script_id 设置时不可用")] = False,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    target = f"script_id:{script_id}" if script_id else f"url:{url}"
    try:
        if bool(url) == bool(script_id):
            return ToolResult.error(
                "设置logpoint失败。",
                "url 与 script_id 必须且只能提供一个：常规脚本用 url；动态脚本（list_requests_or_scripts 的 type=scripts 里列在“动态脚本”一行、没有 url）用 script_id。",
            )
        if script_id and reload:
            return ToolResult.error(
                f"设置{target} 的logpoint失败。",
                "按 script_id 设置的断点不能与 reload 同时使用：页面刷新后 script_id 会失效，断点也随之失效。需要在页面加载阶段捕获数据时，请改用 url 设置。",
            )
        if url.startswith("动态"):
            return ToolResult.error(
                f"设置{target} 的logpoint失败。",
                "动态脚本没有 url，不能用 url 设置断点，请改用它的 script_id。",
            )

        log_message = ", ".join([
            f"'{v}', typeof {v} !== 'undefined' ? {v} : '[undefined]'"
            for v in watch_variables
        ])
        logpoint_uuid = str(uuid.uuid4())
        tagged_message = f"'{LOGPOINT_TAG}','{logpoint_uuid}', {log_message}"

        refresh_note = ""
        if script_id:
            # 脚本失效检查（页面已导航/刷新后旧 script_id 不再可用）
            if browser_oper.debug.is_script_stale(script_id):
                return ToolResult.error(
                    f"设置{target} 的logpoint失败。",
                    "该script_id对应的脚本已失效（页面已刷新或跳转，旧script_id作废）。请重新调用 list_requests_or_scripts(type='scripts') 获取当前页面的新script_id。",
                )
            logpoint = await browser_oper.debug.set_logpoint_by_id(
                logpoint_uuid, script_id, line_number - 1, column_number, tagged_message
            )
            # 请求的位置不一定可断点，浏览器会把断点落到其后最近的可断点处
            actual = logpoint.get("actualLocation") or {}
            actual_line = actual.get("lineNumber", line_number - 1) + 1
            actual_column = actual.get("columnNumber", column_number)
            location_lines = [f"位置: script_id: {script_id} 行 {actual_line} 列 {actual_column}"]
            if (actual_line, actual_column) != (line_number, column_number):
                location_lines.append(
                    "请求的行/列不可断点，断点落在其后最近的可断点处（落在语句开始处时，该语句的赋值尚未执行）"
                )
        else:
            logpoint = await browser_oper.debug.set_logpoint(
                logpoint_uuid, url, line_number - 1, column_number, tagged_message
            )
            # 该 url 的脚本尚未加载或 url 不匹配时命中位置为空，断点要等脚本加载后才生效
            hit_count = len(logpoint.get("locations", []))
            location_lines = [f"位置: {url} 行 {line_number} 列 {column_number}"]
            if hit_count:
                location_lines.append(f"当前命中位置: {hit_count} 处")
            else:
                location_lines.append("当前命中位置: 0 处（该 url 的脚本尚未加载或 url 不匹配，断点会在脚本加载时生效）")

            if reload:
                await browser_oper.dom.reload()
                refresh_note = "页面已刷新，之前的 request_id/script_id 已失效，请重新调用 list_requests_or_scripts 获取新ID。"

        data = "\n".join([
            f"logpoint_uuid: {logpoint_uuid}",
            *location_lines,
            f"监视变量: {', '.join(watch_variables)}",
            f"已刷新页面: {reload}",
        ])
        return ToolResult.ok(
            data=data,
            summary=f"设置{target} 的logpoint成功。{refresh_note}后续用 get_logpoint_data(logpoint_uuid) 读取捕获数据",
        )
    except Exception as e:
        return ToolResult.error(f"设置{target} 的logpoint失败。", _explain_error(e))
