import math
from typing import Dict, List, Any, Tuple

from langchain_core.tools import BaseTool as LCBaseTool
from langchain_openai import OpenAIEmbeddings

from app.graph.tools.base import is_core_tool, tool_to_embedding_text, tool_to_schema


def _cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class ToolRegistry:
    tools: Dict[str, LCBaseTool] = {}
    _embedding_cache: Dict[str, List[float]] = {}

    @classmethod
    def register(cls, tool_obj: LCBaseTool) -> LCBaseTool:
        cls.tools[tool_obj.name] = tool_obj
        return tool_obj

    @classmethod
    def get(cls, name: str) -> LCBaseTool | None:
        return cls.tools.get(name)

    @classmethod
    def all_schemas(cls) -> List[Dict[str, Any]]:
        return [tool_to_schema(t) for t in cls.tools.values()]

    @classmethod
    def core_schemas(cls) -> List[Dict[str, Any]]:
        """
        返回所有核心工具（11个核心逆向工具 + tool_search，共12个）的 schema
        """
        return [tool_to_schema(t) for t in cls.tools.values() if is_core_tool(t)]

    @classmethod
    def searchable_tools(cls) -> List[LCBaseTool]:
        """
        返回所有可通过 tool_search 检索挂载的非核心扩展工具
        """
        return [
            t for t in cls.tools.values()
            if not is_core_tool(t) and t.name != "tool_search"
        ]

    @classmethod
    async def search_tools(
        cls,
        query: str,
        embedding_model: OpenAIEmbeddings,
        top_k: int = 3,
    ) -> List[Tuple[LCBaseTool, float]]:
        """
        使用 OpenAI 兼容格式的 Embedding 模型计算余弦相似度，检索最相关的 top_k 个扩展工具
        """
        candidates = cls.searchable_tools()
        if not candidates:
            return []

        top_k = max(1, min(top_k, len(candidates)))

        # 为尚未缓存向量的候选工具批量计算 embedding
        missing_tools = [t for t in candidates if t.name not in cls._embedding_cache]
        if missing_tools:
            texts = [tool_to_embedding_text(t) for t in missing_tools]
            vectors = await embedding_model.aembed_documents(texts)
            for tool_obj, vec in zip(missing_tools, vectors):
                cls._embedding_cache[tool_obj.name] = vec

        # 计算 query 的 embedding
        query_vec = await embedding_model.aembed_query(query)
        query_lower = query.strip().lower()

        scored: List[Tuple[LCBaseTool, float]] = []
        for tool_obj in candidates:
            tool_vec = cls._embedding_cache[tool_obj.name]
            score = _cosine_similarity(query_vec, tool_vec)
            if tool_obj.name.lower() in query_lower:
                score += 0.25
            scored.append((tool_obj, round(score, 4)))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]
