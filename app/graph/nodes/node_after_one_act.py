from langgraph.runtime import Runtime

from app.common.constants import MAX_TOOL_COUNT
from app.graph.apider_context import ApiderContext
from app.graph.apider_state import ApiderState
from app.util.graph_util import hitl_is_continue
from app.util.log_util import cli_show_final_response, log_trajectory


async def node_after_one_act(state: ApiderState, runtime: Runtime[ApiderContext]):
    tool_count = state["tool_count"]
    user_config = runtime.context["user_config"]
    user_max_tool_count = user_config.get("graph.tool.tool_count", MAX_TOOL_COUNT)
    max_tool_count = state.get("max_tool_count", user_max_tool_count)
    round_tokens = state.get("round_tokens", 0)
    consume_tokens = state.get("consume_tokens", 0)

    # 限制工具调用次数
    if tool_count >= max_tool_count:
        log_trajectory(
            "TOOL_LIMIT_REACHED",
            tool_count=tool_count,
            max_tool_count=max_tool_count,
        )
        is_continue = hitl_is_continue(
            f"工具调用达到最大次数（{state['tool_count']}/{max_tool_count}），是否增加10次工具调用（输入 1 继续，其他结束）"
        )
        if is_continue:
            max_tool_count = tool_count + 10
            log_trajectory("TOOL_LIMIT_EXTENDED", new_max_tool_count=max_tool_count)
        else:
            log_trajectory("TOOL_LIMIT_STOPPED", round_tokens=round_tokens, consume_tokens=consume_tokens)
            cli_show_final_response(
                content="已停止继续调用工具，本轮分析结束。",
                round_tokens=round_tokens,
                total_tokens=consume_tokens,
            )

    return {
        "max_tool_count": max_tool_count,
        "consume_tokens": consume_tokens,
    }
