from langchain_core.output_parsers import JsonOutputParser
from langgraph.runtime import Runtime
from langgraph.types import Overwrite

from app.common.constants import COMPRESS_CONTEXT_RATIO, DEFAULT_LLM_CONTEXT_SIZE
from app.graph.apider_context import ApiderContext
from app.graph.apider_state import ApiderState
from app.util.prompt_util import (
    load_apider_user_message_prompt,
    load_compress_memory_prompt,
    load_prompt,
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
        # 上一次调用 LLM 的完整输入 token + 本轮 assistant tool_calls 与 tool 输出新增的 token
        return input_tokens + count_message_tokens(current_tool_result)

    # 若模型未返回 usage_metadata，则完整估算 system + user + short_memory_context_list 的 token
    user_input = state["user_input"]
    short_memory_context_list = state.get("short_memory_context_list", [])
    facts = state.get("facts", [])
    request_list = state.get("request_list", [])
    script_list = state.get("script_list", [])
    history_compress = state.get("history_compress", {})

    system_message = await load_prompt("apider_system_message.jinja2")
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
    short_memory_context_list = state["short_memory_context_list"]  # 短期tool调用历史
    current_tool_result = state["current_tool_result"]  # 当前turn的记录
    history_compress = state.get("history_compress", {})  # 历史压缩记录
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
    usage_ratio = (tool_token / llm_context_size * 100) if llm_context_size else 0

    print(f"本次tool耗费token{this_token}")
    print(
        f"当前上下文token占用{tool_token}/{llm_context_size} ({usage_ratio:.1f}%)，"
        f"触发压缩阈值(70%):{max_compress_token_size}"
    )

    if tool_token < max_compress_token_size:
        return {
            "history_compress": history_compress,
            "tool_token": tool_token,
        }

    # 加载提示词，调用llm进行总结
    print(f"当前token({tool_token})达到llm上下文({llm_context_size})的70%({max_compress_token_size})，触发压缩")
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
        print("调用压缩llm失败，错误原因：", str(e))
        return {
            "history_compress": history_compress,
            "tool_token": tool_token,
        }

    print(f"压缩后的数据:{history_compress}")

    return {
        "history_compress": history_compress,
        "short_memory_context_list": Overwrite(current_tool_result),
        "tool_token": this_token,
    }
