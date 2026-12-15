import inspect
from typing import Optional

from langchain_core.messages import AIMessage, AIMessageChunk
from langgraph.runtime import Runtime
from langgraph.types import Overwrite

from app.common.constants import DEFAULT_MEMORY_WINDOW_ROUNDS
from app.graph.apider_context import ApiderContext
from app.graph.apider_state import ApiderState, unwrap_memory, unwrap_memory
from app.util.log_util import (
    cli_output,
    cli_show_final_response,
    cli_stream_chunk,
    log_trajectory,
)
from app.util.prompt_util import load_apider_system_message_prompt, load_apider_user_message_prompt


async def invoke_llm_streaming(llm_model_with_tools, messages: list[dict]) -> tuple[AIMessage, bool]:
    """
    优先使用 astream 实时流式输出 LLM 回复并聚合 AIMessage；
    若被 Mock 或不支持异步迭代则回退到 ainvoke。
    返回 (AIMessage, has_streamed_to_cli)
    """
    if hasattr(llm_model_with_tools, "astream"):
        stream_obj = llm_model_with_tools.astream(messages)
        if inspect.isasyncgen(stream_obj) or hasattr(stream_obj, "__aiter__"):
            aggregated: Optional[AIMessageChunk] = None
            has_streamed = False
            async for chunk in stream_obj:
                if aggregated is None:
                    aggregated = chunk
                else:
                    aggregated = aggregated + chunk

                chunk_text = chunk.content if isinstance(chunk.content, str) else ""
                if chunk_text:
                    if not has_streamed:
                        cli_stream_chunk("\n")
                        has_streamed = True
                    cli_stream_chunk(chunk_text)

            if has_streamed:
                cli_output("")

            if aggregated is not None:
                if isinstance(aggregated, AIMessage) and not isinstance(aggregated, AIMessageChunk):
                    return aggregated, has_streamed
                return (
                    AIMessage(
                        content=aggregated.content,
                        additional_kwargs=aggregated.additional_kwargs,
                        response_metadata=aggregated.response_metadata,
                        tool_calls=aggregated.tool_calls,
                        invalid_tool_calls=aggregated.invalid_tool_calls,
                        usage_metadata=aggregated.usage_metadata,
                        id=aggregated.id,
                    ),
                    has_streamed,
                )

    resp: AIMessage = await llm_model_with_tools.ainvoke(messages)
    return resp, False


def _window_messages(long_memory: list[dict], window_rounds: int) -> list[dict]:
    """
    从全量聊天记录里取最近 window_rounds 个往返。
    一次往返 = 一条 assistant(带 tool_calls) 的消息 + 其后所有对应的 tool 结果消息；
    最终回复（assistant 无 tool_calls）也单独算一个往返。
    窗口按消息边界对齐：截取起点必须是 assistant 消息，避免把 tool 结果留在窗口外成为孤儿。
    """
    if window_rounds <= 0 or not long_memory:
        return list(long_memory)

    # 标记每个往返的起始消息下标：assistant（无论有无 tool_calls）开启一个新往返
    round_starts = [i for i, m in enumerate(long_memory) if m.get("role") == "assistant"]
    if not round_starts:
        return list(long_memory)

    if len(round_starts) <= window_rounds:
        return list(long_memory)

    start = round_starts[-window_rounds]
    return list(long_memory[start:])


async def build_agent_messages(state: ApiderState, window_rounds: int = DEFAULT_MEMORY_WINDOW_ROUNDS) -> list[dict]:
    """
    组装发给 LLM 的消息：system 提示词（含历史总结）+ user 消息（需求、事实、脚本/请求清单）+ 全量聊天记录。
    每次都发全量；压缩触发后 long_memory 已被裁到窗口大小，所以这里的"全量"是压缩后的存量。
    window_rounds 参数仅供压缩节点（node_compress_memory）计算压缩范围使用。
    """
    system_message = await load_apider_system_message_prompt(
        history_compress=state.get("history_compress", {}),
    )
    user_message = await load_apider_user_message_prompt(
        user_input=state["user_input"],
        facts=state.get("facts", []),
        request_list=state.get("request_list", ""),
        script_list=state.get("script_list", ""),
    )
    return [
        {"role": "system", "content": system_message},
        {"role": "user", "content": user_message},
        *unwrap_memory(state.get("long_memory_context_list")),
    ]


def count_step_tokens(resp: AIMessage) -> tuple[int, int, int]:
    """
    单次 LLM 调用的 token 用量：(input, output, total)
    """
    usage = resp.usage_metadata or {}
    input_tokens = int(usage.get("input_tokens", 0) or 0)
    output_tokens = int(usage.get("output_tokens", 0) or 0)
    total_tokens = int(usage.get("total_tokens", 0) or (input_tokens + output_tokens))
    return input_tokens, output_tokens, total_tokens


async def node_call_agent(state: ApiderState, runtime: Runtime[ApiderContext]):
    tools = state["tools"]
    round_tokens = state.get("round_tokens", 0)
    consume_tokens = state.get("consume_tokens", 0)
    llm_model = runtime.context["llm_model"]

    # 装载tool
    llm_model_with_tools = llm_model.bind_tools(tools)

    # 本节点在同一次用户提问里会被多次进入（每次工具调用后循环回来）。
    # turn_number 的递增发生在 main.py（每个新用户提问时），这里只读取
    turn_number = state.get("turn_number", 1)

    # 拼接message（全量聊天记录；压缩范围由 node_compress_memory 按 graph.memory.window_rounds 计算）
    messages = await build_agent_messages(state)

    # 实时流式调用 llm
    resp, has_streamed = await invoke_llm_streaming(llm_model_with_tools, messages)

    # 统计本次 LLM 调用消耗的 token
    step_input_tokens, step_output_tokens, step_total_tokens = count_step_tokens(resp)

    round_tokens += step_total_tokens
    consume_tokens += step_total_tokens

    tool_calls = getattr(resp, "tool_calls", None) or []
    log_trajectory(
        "LLM_RESPONSE",
        content=resp.content,
        tool_calls=[
            {"name": tc["name"], "args": tc["args"], "id": tc.get("id")}
            for tc in tool_calls
        ],
        step_input_tokens=step_input_tokens,
        step_output_tokens=step_output_tokens,
        step_total_tokens=step_total_tokens,
        round_tokens=round_tokens,
        consume_tokens=consume_tokens,
    )

    # 若没有 tool_calls，说明本轮用户对话结束、AI 返回最终回复，在 CLI 显示本轮 token 用量（若未流式打印过正文则一并显示）
    if not tool_calls:
        cli_show_final_response(
            content="" if has_streamed else str(resp.content or ""),
            round_tokens=round_tokens,
            total_tokens=consume_tokens,
        )

    return {
        "llm_resp": resp,
        "round_tokens": round_tokens,
        "consume_tokens": consume_tokens,
        "turn_number": turn_number,
        # 最终回复（无 tool_calls）也写入聊天记录：否则下一轮模型看不到自己上一轮给过什么，
        # 会出现"用户要代码/贴报错时重印分析报告"的问题
        **(
            {
                "long_memory_context_list": Overwrite(
                    unwrap_memory(state.get("long_memory_context_list"))
                    + [{"role": "assistant", "content": str(resp.content or "")}]
                )
            }
            if not tool_calls
            else {}
        ),
    }
