import argparse
import asyncio
import uuid
from typing import Optional

from langgraph.types import Command
from playwright.async_api import Playwright, Browser

from app.common.constants import MAX_TOOL_COUNT, USER_CONFIG_PATH
from app.config.user_config import UserConfig
from app.core.browser.browser_oper import BrowserOper
from app.graph.apider_context import ApiderContext
from app.graph.apider_graph import apider_app
from app.graph.apider_state import ApiderState
from app.graph.tools.tool_registry import ToolRegistry
from app.infrastructure.browser import init_playwright_and_browser
from app.infrastructure.compress_memory_llm_model import init_compress_memory_llm_model
from app.infrastructure.embedding_model import init_embedding_model
from app.infrastructure.llm_model import init_llm_model
from app.util.log_util import (
    cli_output,
    get_current_log_file,
    init_trajectory_logger,
    log_trajectory,
)


async def _run_turn(
    user_input: str,
    apider_context: ApiderContext,
    config: dict,
    turn_number: int,
    initial_tools: Optional[list[dict]] = None,
) -> dict:
    """
    执行单轮用户对话（包含多步工具调用与中断恢复）
    """
    log_trajectory("USER_TURN_START", user_input=user_input, turn_number=turn_number)
    # 每个新用户提问轮次重置计数：工具调用次数清零，最大次数回收为配置值（追加额度不跨轮）
    user_config = apider_context["user_config"]
    turn_state: ApiderState = {
        "user_input": user_input,
        "round_tokens": 0,
        "tool_count": 0,
        "max_tool_count": user_config.get("graph.tool.tool_count", MAX_TOOL_COUNT),
        # 每个新用户提问轮次 +1，扩展工具按 (turn_number - 挂载轮次) 到期卸载
        "turn_number": turn_number,
        "mounted_tools": {},
    }
    if initial_tools is not None:
        turn_state["tools"] = initial_tools

    result = await apider_app.ainvoke(turn_state, context=apider_context, config=config)

    while "__interrupt__" in result:
        graph_message = result["__interrupt__"][0].value["message"]
        try:
            resume_input = await asyncio.to_thread(input, graph_message + "\n> ")
        except EOFError:
            # 标准输入已关闭（如管道、后台运行），读不到回答：按“未回答”恢复，由图决定后续
            cli_output("[Apider] 读不到交互输入，按“未回答”继续。")
            resume_input = ""
        except KeyboardInterrupt:
            cli_output("\n[Apider] 已取消提问，按“未回答”继续。")
            resume_input = ""
        log_trajectory("USER_INTERRUPT_RESUME", resume_input=resume_input)
        result = await apider_app.ainvoke(
            Command(resume=resume_input),
            context=apider_context,
            config=config,
        )

    log_trajectory(
        "USER_TURN_END",
        round_tokens=result.get("round_tokens", 0),
        consume_tokens=result.get("consume_tokens", 0),
        tool_count=result.get("tool_count", 0),
    )
    return result


async def main(
    user_input: Optional[str] = None,
    headless: bool = False,
    interactive: bool = False,
):
    browser: Optional[Browser] = None
    playwright: Optional[Playwright] = None

    init_trajectory_logger()
    log_file = get_current_log_file()
    log_trajectory("SESSION_START", headless=headless, log_file=str(log_file))

    try:
        # 初始化config
        user_config = UserConfig(USER_CONFIG_PATH)

        # 初始化 infrastructure
        llm_model = init_llm_model()
        compress_memory_llm_model = init_compress_memory_llm_model()
        embedding_model = init_embedding_model()
        playwright_and_browser = await init_playwright_and_browser(headless)
        playwright = playwright_and_browser["playwright"]
        browser = playwright_and_browser["browser"]

        # 初始化 oper
        context = await browser.new_context()
        page = await context.new_page()
        cdp = await context.new_cdp_session(page)
        await cdp.send("Network.enable")
        await cdp.send("Debugger.enable")
        await cdp.send("Runtime.enable")
        # Page 域用于监听整页跳转/刷新（Page.frameNavigated），以清理失效的 request_id / script_id
        await cdp.send("Page.enable")
        browser_oper = BrowserOper(context, page, cdp)

        # 初始化tools（默认加载 10 个核心分析工具 + tool_search + ask_user + read_skill，共 13 个核心工具）
        tool_registry = ToolRegistry()
        tools = tool_registry.core_schemas()

        apider_context = ApiderContext(
            llm_model=llm_model,
            compress_memory_llm_model=compress_memory_llm_model,
            embedding_model=embedding_model,
            browser_oper=browser_oper,
            tool_registry=tool_registry,
            user_config=user_config,
        )

        thread_id = str(uuid.uuid4())
        config = {"configurable": {"thread_id": thread_id}}
        is_first_turn = True
        turn_number = 0  # 用户提问轮次，每次 _run_turn 前 +1

        cli_output(f"[Apider] 已启动（轨迹日志: {log_file}）")

        # 若命令行传入了初始问题，先执行该轮
        if user_input and user_input.strip():
            turn_number += 1
            await _run_turn(
                user_input=user_input.strip(),
                apider_context=apider_context,
                config=config,
                turn_number=turn_number,
                initial_tools=tools,
            )
            is_first_turn = False
            if not interactive:
                return

        # 交互式多轮 CLI 循环
        cli_output("请输入分析指令（输入 exit / quit / q 退出）：")
        while True:
            try:
                query = await asyncio.to_thread(input, "\nApider> ")
            except (EOFError, KeyboardInterrupt):
                cli_output("\n[Apider] 会话结束。")
                break

            query = query.strip()
            if not query:
                continue
            if query.lower() in {"exit", "quit", "q"}:
                cli_output("[Apider] 会话结束。")
                break

            turn_number += 1
            await _run_turn(
                user_input=query,
                apider_context=apider_context,
                config=config,
                turn_number=turn_number,
                initial_tools=tools if is_first_turn else None,
            )
            is_first_turn = False

    finally:
        log_trajectory("SESSION_END")
        if browser:
            await browser.close()
        if playwright:
            await playwright.stop()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="apider",
        description="Apider - 基于 LLM Agent 的 JavaScript 逆向分析 CLI 助手",
    )
    parser.add_argument(
        "query",
        nargs="?",
        default=None,
        help="要执行的逆向分析指令（不填则进入交互式多轮 CLI 模式）",
    )
    parser.add_argument(
        "-q",
        "--query",
        dest="query_opt",
        default=None,
        help="通过选项指定要执行的逆向分析指令",
    )
    parser.add_argument(
        "--headless",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="是否以无头模式运行浏览器（默认: --no-headless）",
    )
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="执行完初始指令后继续保持交互式多轮对话",
    )
    return parser.parse_args()


def cli() -> None:
    args = parse_args()
    target_query = args.query_opt if args.query_opt is not None else args.query
    asyncio.run(
        main(
            user_input=target_query,
            headless=args.headless,
            interactive=args.interactive or (target_query is None),
        )
    )


if __name__ == "__main__":
    cli()
