from langchain_core.output_parsers import JsonOutputParser
from langgraph.runtime import Runtime
from langgraph.types import Overwrite

from app.common.constants import COMPRESS_CONTEXT_RATIO, DEFAULT_LLM_CONTEXT_SIZE, DEFAULT_MEMORY_WINDOW_ROUNDS
from app.graph.apider_context import ApiderContext
from app.graph.apider_state import ApiderState, unwrap_memory
from app.graph.nodes.node_call_agent import _window_messages
from app.util.log_util import cli_show_compress_start, log_trajectory
from app.util.prompt_util import (
    load_apider_system_message_prompt,
    load_apider_user_message_prompt,
    load_compress_memory_prompt,
)
from app.util.token_count_util import count_message_tokens


def _get_window_rounds(user_config) -> int:
    """聊天记录窗口大小：config 的 graph.memory.window_rounds 可覆盖默认值"""
    return (
        user_config.get("graph.memory.window_rounds", DEFAULT_MEMORY_WINDOW_ROUNDS)
        if user_config
        else DEFAULT_MEMORY_WINDOW_ROUNDS
    )


async def _estimate_current_context_tokens(state: ApiderState, window_rounds: int) -> int:
    """
    结合 LLM 真实返回的 input_tokens 与本轮新增消息的估算 token，计算当前上下文总 token 占用
    """
    llm_resp = state.get("llm_resp")
    usage_metadata = getattr(llm_resp, "usage_metadata", None) or {}
    input_tokens = int(usage_metadata.get("input_tokens", 0) or 0)

    # 发给 LLM 的始终是全量记录：input_tokens 已包含上一条消息之前的全部内容，
    # 本轮增量只需补上最后一条消息（最终回复）之后的估算
    long_memory = unwrap_memory(state.get("long_memory_context_list"))
    if input_tokens > 0:
        # 上一轮如果是最终回复（assistant 无 tool_calls），它尚未计入任何 input_tokens，单独补上
        if long_memory and long_memory[-1].get("role") == "assistant" and not long_memory[-1].get("tool_calls"):
            return input_tokens + count_message_tokens([long_memory[-1]])
        return input_tokens

    user_input = state["user_input"]
    facts = state.get("facts", [])
    request_list = state.get("request_list", "")
    script_list = state.get("script_list", "")
    history_compress = state.get("history_compress", {})

    system_message = await load_apider_system_message_prompt(history_compress=history_compress)
    user_message = await load_apider_user_message_prompt(
        user_input=user_input,
        facts=facts,
        request_list=request_list,
        script_list=script_list,
    )
    full_messages = [
        {"role": "system", "content": system_message},
        {"role": "user", "content": user_message},
        *long_memory,
    ]
    return count_message_tokens(full_messages)


async def node_compress_memory(state: ApiderState, runtime: Runtime[ApiderContext]):
    user_input = state["user_input"]
    long_memory = unwrap_memory(state.get("long_memory_context_list"))
    history_compress = state.get("history_compress", {})
    compress_memory_llm_model = runtime.context["compress_memory_llm_model"]
    user_config = runtime.context["user_config"]
    window_rounds = _get_window_rounds(user_config)

    # 从用户配置获取 LLM 上下文大小，没有就使用默认值
    llm_context_size = (
        user_config.get("graph.llm.context_size")
        or user_config.get("graph.compress.context_size")
        or user_config.get("graph.compress.token_size")
        or DEFAULT_LLM_CONTEXT_SIZE
    )
    max_compress_token_size = int(llm_context_size * COMPRESS_CONTEXT_RATIO)

    # 计算当前上下文 token 占用
    tool_token = await _estimate_current_context_tokens(state, window_rounds)
    usage_ratio = round((tool_token / llm_context_size * 100), 2) if llm_context_size else 0.0

    # 窗口内（最近 N 个往返）与窗口外（待压缩）的划分；无 assistant 消息的边界情况全量保留
    window = _window_messages(long_memory, window_rounds)
    if window and len(window) < len(long_memory):
        to_compress = long_memory[: len(long_memory) - len(window)]
    else:
        to_compress = []

    log_trajectory(
        "MEMORY_CHECK",
        context_tokens=tool_token,
        llm_context_size=llm_context_size,
        usage_ratio_pct=usage_ratio,
        compress_threshold=max_compress_token_size,
        memory_messages=len(long_memory),
        window_messages=len(window),
        to_compress_messages=len(to_compress),
    )

    # 未触发压缩，或窗口外没有可压缩的内容：仅更新 token 计数
    if tool_token < max_compress_token_size or not to_compress:
        return {
            "history_compress": history_compress,
            "tool_token": tool_token,
        }

    # 开始压缩时在 CLI 终端提示，并记录日志
    cli_show_compress_start(tool_token, llm_context_size, max_compress_token_size)
    log_trajectory(
        "MEMORY_COMPRESS_START",
        context_tokens=tool_token,
        llm_context_size=llm_context_size,
        compress_threshold=max_compress_token_size,
        to_compress_messages=len(to_compress),
    )

    chain = compress_memory_llm_model | JsonOutputParser()
    try:
        compress_memory_prompt = await load_compress_memory_prompt(
            user_input,
            history_compress,
            to_compress,
        )
        history_compress = await chain.ainvoke(compress_memory_prompt)

    except Exception as e:
        log_trajectory("MEMORY_COMPRESS_ERROR", error=str(e))
        return {
            "history_compress": history_compress,
            "tool_token": tool_token,
        }

    log_trajectory("MEMORY_COMPRESS_DONE", history_compress=history_compress)

    return {
        "history_compress": history_compress,
        # 压缩完成后只保留窗口内的记录（窗口外的部分已整理进摘要）
        "long_memory_context_list": Overwrite(window),
        "tool_token": tool_token,
    }
