from dataclasses import dataclass
from typing import Any, Dict, List

from langchain_core.tools import BaseTool as LCBaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool


@dataclass
class ToolResult:
    success: bool
    data: List[dict] | None
    summary: str
    error_msg: str

    @classmethod
    def ok(cls, data: List[dict] | None, summary: str) -> "ToolResult":
        return cls(success=True, data=data, summary=summary, error_msg="")

    @classmethod
    def error(cls, summary: str, error_msg: str) -> "ToolResult":
        return cls(success=False, data=None, summary=summary, error_msg=error_msg)


def is_core_tool(tool_obj: LCBaseTool) -> bool:
    extras = getattr(tool_obj, "extras", None) or {}
    return bool(extras.get("is_core", False))


def tool_to_schema(tool_obj: LCBaseTool) -> Dict[str, Any]:
    return convert_to_openai_tool(tool_obj)


def tool_to_embedding_text(tool_obj: LCBaseTool) -> str:
    """
    生成用于 Embedding 向量检索的工具语义描述文本
    """
    schema = tool_to_schema(tool_obj)
    fn = schema.get("function", {})
    properties = fn.get("parameters", {}).get("properties", {})
    args_desc = ", ".join(
        f"{name}({prop.get('type', 'any')}): {prop.get('description', '')}"
        for name, prop in properties.items()
    )
    if args_desc:
        return f"工具名称: {tool_obj.name}\n功能描述: {tool_obj.description}\n参数说明: {args_desc}"
    return f"工具名称: {tool_obj.name}\n功能描述: {tool_obj.description}"
