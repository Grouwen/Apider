from dataclasses import asdict
from typing import List, Dict, Any

from langgraph.errors import GraphInterrupt
from langgraph.runtime import Runtime
from langgraph.types import Overwrite

from app.common.constants import DEFAULT_MAX_TOOL_RESULT_CHARS, EXTENDED_TOOL_KEEP_TURNS
from app.graph.apider_context import ApiderContext
from app.graph.apider_state import ApiderState, unwrap_memory
from app.graph.tools.base import ToolResult, tool_to_schema
from app.util.agent_space_util import offload_large_tool_result
from app.util.log_util import cli_show_tool_call, log_trajectory


def _update_prompt(
    tool_name_str: str,
    tool_args: Dict[str, Any],
    result: ToolResult,
) -> Dict[str, Any]:
    """
    返回需要写回 state 的字段：
    - facts：本轮新增的事实，由调用方并入累计列表
    - script_list / request_list：最近一次 list_requests_or_scripts 返回的可视化纯文本，按 type 整体覆盖
    """
    updates: Dict[str, Any] = {}

    if tool_name_str == "add_facts":
        new_facts = tool_args.get("facts", [])
        if new_facts:
            updates["facts"] = new_facts
    elif tool_name_str == "list_requests_or_scripts" and result.success and result.data:
        # type=scripts 写 script_list，type=requests 写 request_list
        if tool_args.get("type") == "scripts":
            updates["script_list"] = result.data
        else:
            updates["request_list"] = result.data

    return updates


async def node_tool_run(state: ApiderState, runtime: Runtime[ApiderContext]):
    llm_resp = state["llm_resp"]
    tools = list(state.get("tools", []))
    # 复制一份，避免原地修改入参 state
    facts = list(state.get("facts", []))
    tool_count = state.get("tool_count", 0)
    turn_number = state.get("turn_number", 1)
    mounted_tools = dict(state.get("mounted_tools", {}))
    tool_registry = runtime.context["tool_registry"]
    browser_oper = runtime.context["browser_oper"]
    embedding_model = runtime.context.get("embedding_model")
    user_config = runtime.context.get("user_config")
    max_result_chars = (
        user_config.get("graph.tool.max_result_chars", DEFAULT_MAX_TOOL_RESULT_CHARS)
        if user_config
        else DEFAULT_MAX_TOOL_RESULT_CHARS
    )

    # 卸载超过保留轮数的扩展工具（按挂载时的用户提问轮次计算）
    # read_tool_result 是落盘结果的读取通道，落盘文件在整个会话都有效，不随轮次卸载
    expired = [
        name for name, mounted_turn in mounted_tools.items()
        if name != "read_tool_result" and turn_number - mounted_turn >= EXTENDED_TOOL_KEEP_TURNS
    ]
    if expired:
        tools = [t for t in tools if t.get("function", {}).get("name") not in expired]
        for name in expired:
            mounted_tools.pop(name, None)
        log_trajectory("EXTENDED_TOOLS_UNMOUNTED", turn_number=turn_number, unmounted_tools=expired)

    existing_tool_names = {
        t.get("function", {}).get("name")
        for t in tools
        if isinstance(t, dict)
    }

    # ask_user 要先于其它工具处理：它通过 interrupt 暂停整个节点，恢复时节点会从头重新执行，
    # 所以必须排在所有有副作用的操作（执行工具、写日志、落盘）之前，否则其它工具会被重复执行
    ask_user_results: Dict[str, ToolResult] = {}
    ask_user_tool = tool_registry.get("ask_user")
    if ask_user_tool is not None:
        for call in llm_resp.tool_calls:
            if call["name"].strip() == "ask_user":
                try:
                    ask_user_results[call["id"]] = await ask_user_tool.ainvoke(call["args"])
                # GraphInterrupt 是 interrupt 暂停图的信号，必须原样抛出，不能当成工具出错吞掉
                except GraphInterrupt:
                    raise
                except Exception as e:
                    ask_user_results[call["id"]] = ToolResult.error(f"调用工具{call['name']}出现错误", str(e))

    # 调用tool
    results: List[Dict[str, ToolResult]] = []
    state_updates: Dict[str, Any] = {}
    for call in llm_resp.tool_calls:
        tool_name_str = call["name"].strip()
        tool_args = call["args"]
        if call["id"] in ask_user_results:
            # ask_user 已在循环前处理（见上），直接复用结果
            result = ask_user_results[call["id"]]
        else:
            try:
                tool = tool_registry.get(tool_name_str)
                if tool is None:
                    raise ValueError(f"未找到工具: {tool_name_str}")
                invoke_args = {**tool_args, "browser_oper": browser_oper}
                if tool_name_str == "tool_search":
                    invoke_args["tool_registry"] = tool_registry
                    invoke_args["embedding_model"] = embedding_model
                result: ToolResult = await tool.ainvoke(invoke_args)

                # 若为 tool_search，将检索到的扩展工具 schema 动态挂载到 state["tools"]，
                # 并记录挂载轮次（供到期卸载；同一工具重复检索时刷新轮次）
                if tool_name_str == "tool_search" and result.success:
                    mounted_schemas = (result.extra or {}).get("mounted_schemas") or []
                    for schema in mounted_schemas:
                        matched_name = schema.get("function", {}).get("name")
                        if schema and matched_name and matched_name not in existing_tool_names:
                            tools.append(schema)
                            existing_tool_names.add(matched_name)
                        if schema and matched_name:
                            mounted_tools[matched_name] = turn_number
            except Exception as e:
                result = ToolResult.error(f"调用工具{call['name']}出现错误", str(e))

        # 若返回结果过大，自动落盘到根目录 agent_space/。read_tool_result 已是核心工具（首轮已绑定），
        # 此挂载分支仅兜底：兼容旧 checkpoint 会话等未绑定的场景
        raw_result_text = result.to_text()
        offloaded_result = offload_large_tool_result(
            tool_name=tool_name_str,
            call_id=call.get("id", "call"),
            result=result,
            max_chars=max_result_chars,
        )
        if offloaded_result is not None:
            result = offloaded_result
            if "read_tool_result" not in existing_tool_names:
                read_tool = tool_registry.get("read_tool_result")
                if read_tool is not None:
                    tools.append(tool_to_schema(read_tool))
                    existing_tool_names.add("read_tool_result")
                    mounted_tools["read_tool_result"] = turn_number

        # 需要写回 state / prompt
        updates = _update_prompt(tool_name_str, tool_args, result)
        facts.extend(updates.get("facts", []))
        state_updates.update({key: val for key, val in updates.items() if key != "facts"})

        results.append({call["id"]: result})
        # add_facts 是写回已确认的事实，ask_user 是向用户提问，read_skill 是读技能文档，
        # 都不属于探索，不计入工具调用次数
        if tool_name_str not in ("add_facts", "ask_user", "read_skill"):
            tool_count += 1

        # CLI 显示工具调用过程（工具名 + 结果）并写入轨迹日志
        cli_show_tool_call(tool_name_str, result)
        log_trajectory(
            "TOOL_RUN",
            tool_count=tool_count,
            tool_name=tool_name_str,
            tool_args=tool_args,
            result=asdict(result),
            offloaded_file=(result.extra or {}).get("offloaded_file") if result.extra else None,
            raw_result_chars=len(raw_result_text),
        )

    final_results: List[Dict[str, Any]] = []
    final_results.append({
        "role": "assistant",
        "content": llm_resp.content or "",
        "tool_calls": [
            tc if isinstance(tc, dict) else tc.model_dump()
            for tc in llm_resp.tool_calls
        ],
    })

    # 处理tool_result变为可视化纯文本
    for tool_result in results:
        ((call_id, result),) = tool_result.items()
        result: ToolResult
        final_results.append({
            "role": "tool",
            "tool_call_id": call_id,
            "content": result.to_text(),
        })

    return {
        "tools": tools,
        "tool_count": tool_count,
        "mounted_tools": mounted_tools,
        # 全量聊天记录整体覆盖（本往返 = assistant(tool_calls) + 各 tool 结果）
        "long_memory_context_list": Overwrite(
            unwrap_memory(state.get("long_memory_context_list")) + final_results
        ),
        "facts": facts,
        **state_updates,
    }
