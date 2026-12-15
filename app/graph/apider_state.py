from operator import add
from typing import TypedDict, List, Dict, Any, Annotated

from langchain_core.messages import AIMessage


class ApiderState(TypedDict):
    user_input: str # 用户输入
    tools:List[dict] # 工具列表

    llm_resp:AIMessage # llm回复

    long_memory_context_list: Annotated[List[Dict[str, Any]], add] # 长期记忆（工具执行结果）
    short_memory_context_list: Annotated[List[Dict[str, Any]], add] # 短期记忆（工具执行结果）
    current_tool_result:List[dict] # 本次轮次的tool执行结果与ai message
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
