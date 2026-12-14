from typing import Annotated

import aiofiles
from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry
from app.util.skill_util import resolve_skill_file


@ToolRegistry.register
@tool(
    "read_skill",
    description=(
        "读取技能文档（skills/ 目录下的 Markdown 文件），返回文件全文。"
        "path 按系统提示词的技能索引和 SKILL.md 里给出的路径原样传入。"
        "只允许读 skills/ 下的 .md 文件，不能读其他任何文件。"
        "调用不计入探索预算；上下文压缩恢复后不要重读已读过的技能文件"
    ),
    extras={"is_core": True},
)
async def read_skill(
    path: Annotated[str, Field(description="技能文件路径，相对 skills/ 目录，如 web-api-reverse/SKILL.md 或 web-api-reverse/references/xxx.md")],
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    try:
        file_path = resolve_skill_file(path)
        async with aiofiles.open(file_path, mode="r", encoding="utf-8") as f:
            content = await f.read()
        if not content.strip():
            return ToolResult.error(f"读取skill失败（path={path}）", "文件是空的")
        return ToolResult.ok(data=content, summary=f"已读取 skill 文件：{path}（{len(content)} 字符）")
    except (ValueError, FileNotFoundError, OSError) as e:
        return ToolResult.error(f"读取skill失败（path={path}）", str(e))
