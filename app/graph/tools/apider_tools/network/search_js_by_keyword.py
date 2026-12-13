import bisect
import re
from typing import Annotated, List

from langchain_core.tools import InjectedToolArg, tool
from pydantic import Field, SkipValidation

from app.core.browser.browser_oper import BrowserOper
from app.graph.tools.base import ToolResult, format_numbered_lines
from app.graph.tools.tool_registry import ToolRegistry


def _search_one(
    js_code: str,
    lines: List[str],
    keyword: str,
    is_regex: bool,
    case_sensitive: bool,
    max_matches: int = 10,
    context_chars: int = 200,
):
    if is_regex:
        regex_flags = 0 if case_sensitive else re.IGNORECASE
        compiled = re.compile(keyword, regex_flags)
    else:
        escaped = re.escape(keyword)
        regex_flags = 0 if case_sensitive else re.IGNORECASE
        compiled = re.compile(escaped, regex_flags)

    line_offsets = []
    offset = 0
    for line in lines:
        line_offsets.append(offset)
        offset += len(line) + 1

    def char_to_line_col(char_offset: int) -> tuple:
        idx = bisect.bisect_right(line_offsets, char_offset) - 1
        line_no = idx + 1
        col = char_offset - line_offsets[idx]
        return line_no, col

    all_matches = []
    for m in compiled.finditer(js_code):
        if len(all_matches) >= max_matches:
            break
        start_line, start_col = char_to_line_col(m.start())
        end_line, end_col = char_to_line_col(m.end())
        all_matches.append({
            "column_start": m.start(),
            "column_end": m.end(),
            "line_start": start_line,
            "line_end": end_line,
            "col_start": start_col,
            "col_end": end_col,
            "matched_text": m.group(),
        })

    groups: list[list[dict]] = []
    for match in all_matches:
        if not groups:
            groups.append([match])
        else:
            last_group = groups[-1]
            last_end_with_ctx = last_group[-1]["column_end"] + context_chars
            if match["column_start"] <= last_end_with_ctx:
                last_group.append(match)
            else:
                groups.append([match])

    results = []
    for group in groups:
        first = group[0]
        last = group[-1]
        ctx_start = max(0, first["column_start"] - context_chars)
        ctx_end = min(len(js_code), last["column_end"] + context_chars)
        prefix = "..." if ctx_start > 0 else ""
        suffix = "..." if ctx_end < len(js_code) else ""
        context = f"{prefix}{js_code[ctx_start:ctx_end]}{suffix}"

        matched_texts = [m["matched_text"] for m in group]
        unique_texts = list(dict.fromkeys(matched_texts))
        results.append({
            "line_start": first["line_start"],
            "line_end": last["line_end"],
            "column_start": first["col_start"],
            "column_end": last["col_end"],
            "matched_text": " | ".join(unique_texts),
            "context": context,
            "match_count": len(group),
        })

    return results


@ToolRegistry.register
@tool("search_js_by_keyword", description="在js中通过关键词进行搜索", extras={"is_core": True})
async def search_js_by_keyword(
    script_id_list: Annotated[List[str], Field(description="要获取的js的script_id")],
    keyword: Annotated[str, Field(description="要搜索的关键字")],
    is_regex: Annotated[bool, Field(description="是否开启正则")],
    case_sensitive: Annotated[bool, Field(description="是否区分大小写")],
    max_matches: Annotated[int, Field(description="最多返回的匹配结果数量，默认10")] = 10,
    context_chars: Annotated[int, Field(description="匹配点前后各截取的字符数，默认200")] = 200,
    browser_oper: Annotated[BrowserOper | None, InjectedToolArg, SkipValidation] = None,
) -> ToolResult:
    sections: List[str] = []
    for script_id in script_id_list:
        # 脚本失效检查（页面已导航/刷新后旧 script_id 不再可用）
        if browser_oper.debug.is_script_stale(script_id):
            sections.append(
                f"=== script_id: {script_id} ===\n该script_id对应的脚本已失效（页面已刷新或跳转）。请重新调用 list_scripts 获取新script_id。"
            )
            continue

        code_with_lines = await browser_oper.debug.get_script_code_by_id(script_id)
        lines = [item["code"] for item in code_with_lines]
        js_code = "\n".join(lines)
        try:
            result = _search_one(
                js_code, lines, keyword, is_regex, case_sensitive, max_matches, context_chars
            )
        except re.error as e:
            sections.append(f"=== script_id: {script_id} ===\n使用re匹配错误，错误原因:{str(e)}")
            continue

        if not result:
            sections.append(f"=== script_id: {script_id} ===\n未搜索到 '{keyword}' 的匹配结果")
            continue

        block_lines = [f"=== script_id: {script_id} (共命中 {len(result)} 处) ==="]
        for idx, match in enumerate(result, start=1):
            block_lines.append(
                f"[匹配 #{idx}] 行 {match['line_start']}..{match['line_end']}, "
                f"列 {match['column_start']}..{match['column_end']} | 命中词: {match['matched_text']}"
            )
            block_lines.append(format_numbered_lines(match["context"], start_line=match["line_start"]))
        sections.append("\n".join(block_lines))

    return ToolResult.ok(
        data="\n\n".join(sections),
        summary=f"在script_id_list:{script_id_list.__str__()}中搜索关键字成功",
    )
