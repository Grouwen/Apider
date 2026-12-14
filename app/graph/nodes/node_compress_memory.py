from langchain_core.output_parsers import JsonOutputParser
from langgraph.runtime import Runtime
from langgraph.types import Overwrite

from app.common.constants import COMPRESS_CONTEXT_RATIO, DEFAULT_LLM_CONTEXT_SIZE
from app.graph.apider_context import ApiderContext
from app.graph.apider_state import ApiderState
from app.util.log_util import cli_show_compress_start, log_trajectory
from app.util.prompt_util import (
    load_apider_system_message_prompt,
    load_apider_user_message_prompt,
    load_compress_memory_prompt,
)
from app.util.token_count_util import count_message_tokens


async def _estimate_current_context_tokens(state: ApiderState) -> int:
    """
    结合 LLM 真实返回的 input_tokens 与本轮新增工具结果的估算 token，计算当前上下文总 token 占用
    """
    llm_resp = state.get("llm_resp")
    current_tool_result = state.get("current_tool_result", [])
    usage_metadata = getattr(llm_resp, "usage_metadata", None) or {}
    input_tokens = int(usage_metadata.get("input_tokens", 0) or 0)

    if input_tokens > 0:
        return input_tokens + count_message_tokens(current_tool_result)

    user_input = state["user_input"]
    short_memory_context_list = state.get("short_memory_context_list", [])
    facts = state.get("facts", [])
    request_list = state.get("request_list", "")
    script_list = state.get("script_list", "")
    history_compress = state.get("history_compress", {})

    system_message = await load_apider_system_message_prompt()
    user_message = await load_apider_user_message_prompt(
        user_input=user_input,
        facts=facts,
        request_list=request_list,
        script_list=script_list,
        history_compress=history_compress,
    )
    full_messages = [
        {"role": "system", "content": system_message},
        {"role": "user", "content": user_message},
        *short_memory_context_list,
    ]
    return count_message_tokens(full_messages)


async def node_compress_memory(state: ApiderState, runtime: Runtime[ApiderContext]):
    user_input = state["user_input"]
    short_memory_context_list = state["short_memory_context_list"]
    current_tool_result = state["current_tool_result"]
    history_compress = state.get("history_compress", {})
    compress_memory_llm_model = runtime.context["compress_memory_llm_model"]
    user_config = runtime.context["user_config"]

    # 从用户配置获取 LLM 上下文大小，没有就使用默认值
    llm_context_size = (
        user_config.get("graph.llm.context_size")
        or user_config.get("graph.compress.context_size")
        or user_config.get("graph.compress.token_size")
        or DEFAULT_LLM_CONTEXT_SIZE
    )
    max_compress_token_size = int(llm_context_size * COMPRESS_CONTEXT_RATIO)

    # 计算当前上下文 token 占用
    this_token = count_message_tokens(current_tool_result)
    tool_token = await _estimate_current_context_tokens(state)
    usage_ratio = round((tool_token / llm_context_size * 100), 2) if llm_context_size else 0.0

    log_trajectory(
        "MEMORY_CHECK",
        this_turn_tool_tokens=this_token,
        context_tokens=tool_token,
        llm_context_size=llm_context_size,
        usage_ratio_pct=usage_ratio,
        compress_threshold=max_compress_token_size,
    )

    if tool_token < max_compress_token_size:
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
    )

    chain = compress_memory_llm_model | JsonOutputParser()
    no_current_tool_result = [
        item for item in short_memory_context_list if item not in current_tool_result
    ]
    try:
        compress_memory_prompt = await load_compress_memory_prompt(
            user_input,
            history_compress,
            no_current_tool_result,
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
        "short_memory_context_list": Overwrite(current_tool_result),
        "tool_token": this_token,
    }
