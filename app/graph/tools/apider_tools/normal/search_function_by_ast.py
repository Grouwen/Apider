from typing import Annotated

import esprima
from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry
from app.util.ast_util import find_functions_by_keyword


@ToolRegistry.register
@tool("search_function_by_ast", description="使用ast，根据script_id在js文件中根据keyword进行搜索，返回function")
async def search_function_by_ast(
    script_id: Annotated[str, Field(description="js文件的script_id")],
    keyword: Annotated[str, Field(description="搜索关键词")],
    max_chars: Annotated[int, Field(description="最大字符数，默认1000")] = 1000,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    try:
        code_with_line_list = await browser_oper.debug.get_script_code_by_id(script_id)
        js_code = "".join(code_with_line["code"] for code_with_line in code_with_line_list)
        functions_dict = await find_functions_by_keyword(js_code, keyword)
        result = [{
            "function_name": function["name"],
            "function_code": function["source"][:max_chars],
            "function_line": function["line"],
            "function_column": function["column"],
        } for function in functions_dict]

        if len(functions_dict) > 0:
            return ToolResult.ok(
                result,
                f"在script_id:{script_id}中搜索到包含'{keyword}'的function共{len(functions_dict)}条",
            )
        return ToolResult.error(f"在script_id:{script_id}中搜索{keyword}发生错误", "未搜索到结果")
    except esprima.Error as e:
        return ToolResult.error(
            f"使用esprima解析js发生错误，script_id:{script_id},keyword:{keyword}",
            str(e),
        )
    except Exception as e:
        return ToolResult.error(f"在script_id:{script_id}中搜索{keyword}发生未知错误", str(e))
