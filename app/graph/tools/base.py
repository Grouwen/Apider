from dataclasses import dataclass
from typing import Any, Dict, Optional

from langchain_core.tools import BaseTool as LCBaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool


@dataclass
class ToolResult:
    success: bool
    data: Optional[str]
    summary: str
    error_msg: str
    extra: Optional[Dict[str, Any]] = None

    @classmethod
    def ok(
        cls,
        data: Optional[str],
        summary: str,
        extra: Optional[Dict[str, Any]] = None,
    ) -> "ToolResult":
        return cls(success=True, data=data, summary=summary, error_msg="", extra=extra)

    @classmethod
    def error(cls, summary: str, error_msg: str) -> "ToolResult":
        return cls(success=False, data=None, summary=summary, error_msg=error_msg, extra=None)

    def to_text(self) -> str:
        """
        将 ToolResult 转换为传给 LLM 的可视化纯文本内容
        """
        if self.success:
            if self.data:
                return f"{self.summary}\n{self.data}"
            return self.summary
        if self.error_msg:
            return f"{self.summary}\n错误信息：{self.error_msg}"
        return self.summary


def format_numbered_lines(text: str, start_line: int = 1) -> str:
    """
    将多行文本格式化为 `1| xxx` 的可视化行号文本
    """
    lines = text.splitlines()
    if not lines:
        return f"{start_line}| "
    return "\n".join(f"{start_line + idx}| {line}" for idx, line in enumerate(lines))


def is_core_tool(tool_obj: LCBaseTool) -> bool:
    extras = getattr(tool_obj, "extras", None) or {}
    return bool(extras.get("is_core", False))


def tool_to_schema(tool_obj: LCBaseTool) -> Dict[str, Any]:
    raw_schema = convert_to_openai_tool(tool_obj)
    fn = raw_schema.get("function", {})
    params = fn.get("parameters", {})
    raw_props = params.get("properties", {})

    properties: Dict[str, Any] = {}
    for name, prop in raw_props.items():
        clean_prop: Dict[str, Any] = {
            "type": prop.get("type", "string"),
            "description": prop.get("description", ""),
        }
        if "items" in prop:
            clean_prop["items"] = prop["items"]
        properties[name] = clean_prop

    return {
        "type": "function",
        "function": {
            "name": fn.get("name", tool_obj.name),
            "description": fn.get("description", tool_obj.description),
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(params.get("required", [])),
            },
        },
    }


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
