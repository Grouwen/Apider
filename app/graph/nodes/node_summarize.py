from langgraph.runtime import Runtime

from app.graph.apider_context import ApiderContext
from app.graph.apider_state import ApiderState
from app.graph.nodes.node_call_agent import (
    build_agent_messages,
    count_step_tokens,
    invoke_llm_streaming,
)
from app.util.log_util import cli_show_final_response, log_trajectory
from app.util.prompt_util import load_prompt


async def node_summarize(state: ApiderState, runtime: Runtime[ApiderContext]):
    """
    工具调用次数达到上限、且用户选择不再继续时执行：调用一次 LLM 总结当前进展，然后结束本轮。
    这里不绑定工具，模型无法再发起工具调用，因此只会调用这一次。
    """
    round_tokens = state.get("round_tokens", 0)
    consume_tokens = state.get("consume_tokens", 0)
    llm_model = runtime.context["llm_model"]

    messages = await build_agent_messages(state)
    messages.append({"role": "user", "content": await load_prompt("apider_summarize_message.jinja2")})

    resp, has_streamed = await invoke_llm_streaming(llm_model, messages)

    step_input_tokens, step_output_tokens, step_total_tokens = count_step_tokens(resp)
    round_tokens += step_total_tokens
    consume_tokens += step_total_tokens

    log_trajectory(
        "SUMMARIZE_RESPONSE",
        content=resp.content,
        step_input_tokens=step_input_tokens,
        step_output_tokens=step_output_tokens,
        step_total_tokens=step_total_tokens,
        round_tokens=round_tokens,
        consume_tokens=consume_tokens,
    )

    # CLI 显示本轮 token 用量（正文已流式打印，未打印时在此一并显示）
    cli_show_final_response(
        content="" if has_streamed else str(resp.content or ""),
        round_tokens=round_tokens,
        total_tokens=consume_tokens,
    )

    return {
        "llm_resp": resp,
        "round_tokens": round_tokens,
        "consume_tokens": consume_tokens,
    }
