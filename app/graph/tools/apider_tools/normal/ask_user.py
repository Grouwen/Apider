from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry
from app.util.graph_util import ask_user_input


@ToolRegistry.register
@tool(
    "ask_user",
    description=(
        "向用户提问并等待回答，用户的回答会作为本工具的结果返回。"
        "只在缺少必要信息、无法自己继续时调用：例如需要用户提供登录账号或验证码、"
        "需要用户在浏览器里完成人机验证/登录后告知、关键分支需要用户决定。"
        "提问要具体，一次问清；能通过工具自己查到的问题不要问用户"
    ),
    extras={"is_core": True},
)
async def ask_user(
    question: Annotated[str, Field(description="要问用户的问题：写清需要用户提供什么、为什么需要")],
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    answer = ask_user_input(question)
    return ToolResult.ok(data=f"用户的回答：{answer}", summary="已收到用户的回答")
