from typing import TypedDict, List, Dict, Any

from langchain_core.messages import AIMessage
from langgraph.types import Overwrite


class ApiderState(TypedDict):
    user_input: str # 用户输入
    tools:List[dict] # 工具列表

    llm_resp:AIMessage # llm回复

    # 全量聊天记录（assistant 带 tool_call 的消息 + tool 结果消息 + 最终回复）。
    # 每轮由 node_tool_run / node_call_agent 用 Overwrite 整体覆盖；
    # 发给 LLM 时由 build_agent_messages 截取最近 N 个往返，压缩时窗口外的部分被整理成摘要
    long_memory_context_list: List[Dict[str, Any]]
    tool_count: int # 调用工具次数

    history_compress: Dict[str,Any] # 历史工具调用总结

    round_tokens: int # 当前一轮用户对话累计消耗的token数
    consume_tokens:int # 记录累计消耗的总token数
    max_tool_count:int # 最大工具调用次数

    tool_token:int # 当前上下文token占用估算，达到llm上下文大小(config: graph.llm.context_size)的70%时触发压缩

    request_list:str # 最近一次 list_requests_or_scripts(type="requests") 返回的可视化纯文本
    script_list:str # 最近一次 list_requests_or_scripts(type="scripts") 返回的可视化纯文本
    facts:List[str] # 已确认的事实
    turn_number:int # 当前是本会话第几轮用户提问（从 1 开始）；扩展工具按此判断是否到期卸载
    mounted_tools:Dict[str,int] # tool_search 挂载的扩展工具名 -> 挂载时的轮次；超过保留轮数自动卸载


def unwrap_memory(value) -> List[Dict[str, Any]]:
    """langgraph 的 Overwrite 包装对象在下游节点读取时不会自动解包，取真实列表"""
    if isinstance(value, Overwrite):
        return list(value.value)
    return list(value or [])
