from typing import Annotated, Any

from langchain_core.tools import InjectedToolArg, tool
from langchain_openai import OpenAIEmbeddings
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult, format_numbered_lines, tool_to_schema
from app.graph.tools.tool_registry import ToolRegistry
from app.infrastructure.embedding_model import init_embedding_model


@ToolRegistry.register
@tool(
    "tool_search",
    description=(
        "检索并解锁非核心扩展工具。当默认的11个核心工具无法满足当前需求时（例如：需要获取页面可访问性树/点击元素/输入文本/滚动页面、"
        "获取浏览器Cookie、通过AST按关键词搜索JS函数、把压缩成一行的JS可读化（格式化、常量折叠）、查看JS脚本元信息详情、"
        "设置Logpoint日志断点或获取断点数据、"
        "读取 agent_space/ 下落盘的大结果文件），"
        "调用此工具传入自然语言描述或关键词，检索匹配的扩展工具并自动挂载到当前会话中供后续调用。"
    ),
    extras={"is_core": True},
)
async def tool_search(
    query: Annotated[str, Field(description="要检索的工具功能描述或关键词，例如：'获取cookie'、'点击页面按钮或输入内容'、'AST搜索函数'、'设置日志断点logpoint'")],
    top_k: Annotated[int, Field(description="返回最匹配的扩展工具数量，默认3")] = 3,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
    tool_registry: Annotated[Any, InjectedToolArg, SkipValidation] = None,
    embedding_model: Annotated[OpenAIEmbeddings | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    try:
        registry = tool_registry or ToolRegistry()
        emb = embedding_model or init_embedding_model()
        matched = await registry.search_tools(
            query=query,
            embedding_model=emb,
            top_k=top_k,
        )
        if not matched:
            return ToolResult.error("未检索到匹配的扩展工具", "候选扩展工具列表为空")

        matched_names = []
        lines = []
        schemas = []
        for idx, (tool_obj, score) in enumerate(matched, start=1):
            matched_names.append(tool_obj.name)
            schema = tool_to_schema(tool_obj)
            schemas.append(schema)
            props = schema["function"]["parameters"].get("properties", {})
            required = schema["function"]["parameters"].get("required", [])
            props_text = ", ".join(
                f"{name}:{prop.get('type', 'any')}{('(必填)' if name in required else '(可选)')}"
                for name, prop in props.items()
            )
            lines.append(f"{idx}| [{tool_obj.name}] {tool_obj.description}")
            if props_text:
                lines.append(f"   参数: {props_text}")

        data = "\n".join([
            "以下扩展工具已自动挂载到当前会话，下一轮可直接调用：",
            *lines,
        ])

        return ToolResult.ok(
            data=data,
            summary=f"检索工具成功，已挂载扩展工具：{', '.join(matched_names)}",
            extra={"mounted_schemas": schemas},
        )
    except Exception as e:
        return ToolResult.error(f"检索工具失败（query={query}）", str(e))
