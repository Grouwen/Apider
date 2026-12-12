from typing import Annotated, Any

from langchain_core.tools import InjectedToolArg, tool
from langchain_openai import OpenAIEmbeddings
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult, tool_to_schema
from app.graph.tools.tool_registry import ToolRegistry
from app.infrastructure.embedding_model import init_embedding_model


@ToolRegistry.register
@tool(
    "tool_search",
    description=(
        "检索并解锁非核心扩展工具。当默认的11个核心工具无法满足当前需求时（例如：需要获取页面可访问性树/点击元素/输入文本/滚动页面、"
        "获取浏览器Cookie、通过AST按关键词搜索JS函数、查看JS脚本元信息详情、设置Logpoint日志断点或获取断点数据），"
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

        data = []
        matched_names = []
        for tool_obj, score in matched:
            schema = tool_to_schema(tool_obj)
            matched_names.append(tool_obj.name)
            data.append({
                "name": tool_obj.name,
                "description": tool_obj.description,
                "score": score,
                "schema": schema,
            })

        return ToolResult.ok(
            data=data,
            summary=f"检索工具成功，已为您挂载扩展工具：{', '.join(matched_names)}，后续轮次可直接调用这些工具。",
        )
    except Exception as e:
        return ToolResult.error(f"检索工具失败（query={query}）", str(e))
