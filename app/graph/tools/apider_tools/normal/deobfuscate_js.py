from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult
from app.graph.tools.tool_registry import ToolRegistry
from app.util.ast_util import AstParseError, AstSyntaxError, deobfuscate_js as run_deobfuscate


@ToolRegistry.register
@tool(
    "deobfuscate_js",
    description=(
        "把压缩成一行的 JS 可读化（反混淆的基础步骤，只做不改变运行结果的处理）：格式化成多行、"
        "折叠常量表达式、还原被转义或进制伪装的字面量（如 \"\\x61\" → \"a\"、0x1f → 31）、把 obj[\"a\"] 写成 obj.a。"
        "不解密字符串数组、不还原控制流。"
        "结果通常很大，会落盘到 agent_space/，用 read_tool_result 按行号或关键词读取。"
        "处理后的文件只用于阅读：行列号与原脚本不一致，下断点、查 initiator 仍要用原脚本的 script_id"
    ),
)
async def deobfuscate_js(
    script_id: Annotated[str, Field(description="要处理的js文件的script_id")],
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    try:
        # 脚本失效检查（页面已导航/刷新后旧 script_id 不再可用）
        if browser_oper.debug.is_script_stale(script_id):
            return ToolResult.error(
                f"可读化script_id:{script_id}失败",
                "该script_id对应的脚本已失效（页面已刷新或跳转，旧script_id作废）。请重新调用 list_requests_or_scripts(type='scripts') 获取当前页面的新script_id，再用新script_id调用本工具。",
            )

        code_with_line_list = await browser_oper.debug.get_script_code_by_id(script_id)
        # 必须带换行拼回源码：不带换行会让 // 注释吞掉后面的全部代码
        js_code = "\n".join(code_with_line["code"] for code_with_line in code_with_line_list)
        readable_code, stats, parse_errors = await run_deobfuscate(js_code)

        # 有语法错误时只能部分解析，结果可能不完整，需要一并告知
        parse_error_note = f"；该脚本有 {len(parse_errors)} 处语法解析错误，结果可能不完整" if parse_errors else ""
        summary = (
            f"可读化script_id:{script_id}成功：{stats.get('lines_before', '?')} 行 → {stats.get('lines_after', '?')} 行，"
            f"常量折叠 {stats.get('folded', 0)} 处，obj[\"a\"] 改写 {stats.get('dot', 0)} 处{parse_error_note}"
        )
        return ToolResult.ok(data=readable_code, summary=summary)
    except AstSyntaxError as e:
        return ToolResult.error(f"可读化script_id:{script_id}失败", f"JS 解析失败：{e}")
    except AstParseError as e:
        return ToolResult.error(f"可读化script_id:{script_id}失败", str(e))
    except Exception as e:
        return ToolResult.error(f"可读化script_id:{script_id}发生未知错误", str(e))
