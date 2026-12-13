import uuid
from typing import Annotated, List

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.common.constants import LOGPOINT_TAG
from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry


@ToolRegistry.register
@tool("set_logpoint", description="设置日志断点，在console中打印变量")
async def set_logpoint(
    url: Annotated[str, Field(description="js文件的url")],
    line_number: Annotated[int, Field(description="设置logpoint的行数，从1开始")],
    watch_variables: Annotated[List[str], Field(description="要在断点中查看的变量名")],
    column_number: Annotated[int, Field(description="设置logpoint的列数，从0开始，默认0")] = 0,
    reload: Annotated[bool, Field(description="设置断点后是否需要刷新。用于获得初始化数据，默认False")] = False,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    try:
        log_message = ", ".join([
            f"'{v}', typeof {v} !== 'undefined' ? {v} : '[undefined]'"
            for v in watch_variables
        ])
        logpoint_uuid = str(uuid.uuid4())
        tagged_message = f"'{LOGPOINT_TAG}','{logpoint_uuid}', {log_message}"

        await browser_oper.debug.set_logpoint(
            logpoint_uuid, url, line_number - 1, column_number, tagged_message
        )
        if reload:
            await browser_oper.dom.reload()
            refresh_note = "页面已刷新，之前的 request_id/script_id 已失效，请重新调用 list_requests / list_scripts 获取新ID。"
        else:
            refresh_note = ""

        data = "\n".join([
            f"logpoint_uuid: {logpoint_uuid}",
            f"位置: {url} 行 {line_number} 列 {column_number}",
            f"监视变量: {', '.join(watch_variables)}",
            f"已刷新页面: {reload}",
        ])
        return ToolResult.ok(
            data=data,
            summary=f"设置url:{url} 的logpoint成功。{refresh_note}后续用 get_logpoint_data(logpoint_uuid) 读取捕获数据",
        )
    except Exception as e:
        return ToolResult.error(f"设置url:{url} 的logpoint失败。", str(e))
