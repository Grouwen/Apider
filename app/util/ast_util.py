import asyncio
import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Tuple

# JS AST 脚本目录（Node + Babel），依赖见 js_ast/package.json
_JS_AST_DIR = Path(__file__).resolve().parents[2] / "js_ast"
_PROCESS_TIMEOUT = 60


class AstParseError(Exception):
    """AST 处理无法进行（环境缺失或脚本出错），str(e) 是给调用方看的处理说明"""


class AstSyntaxError(AstParseError):
    """JS 源码解析不了（语法错误、嵌套过深等），str(e) 是解析器给出的原因"""


async def _run_node_script(script: Path, payload: Dict[str, Any]) -> Dict[str, Any]:
    """把 payload 以 JSON 交给 Node 执行 js_ast/ 下的脚本，返回脚本输出的 JSON"""
    node = shutil.which("node")
    if node is None:
        raise AstParseError(
            "未找到 Node.js，无法处理 JS。请先安装 Node.js（https://nodejs.org），并确认 node 命令在 PATH 中"
        )
    try:
        proc = await asyncio.create_subprocess_exec(
            node,
            str(script),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as e:
        raise AstParseError(f"启动 Node.js 失败：{e}") from e

    # 源码可能有几 MB，超过 Windows 命令行长度上限，所以经标准输入传给脚本
    payload_bytes = json.dumps(payload, ensure_ascii=True).encode("ascii")
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(payload_bytes), timeout=_PROCESS_TIMEOUT)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise AstParseError(f"处理 JS 超时（超过 {_PROCESS_TIMEOUT} 秒），脚本可能过大") from None

    try:
        result = json.loads(stdout.decode("utf-8", errors="replace"))
    except ValueError:
        detail = stderr.decode("utf-8", errors="replace").strip()[:300] or "没有任何输出"
        raise AstParseError(f"JS 脚本异常退出（exit={proc.returncode}）：{detail}") from None

    if result.get("missing_dependency"):
        raise AstParseError("缺少 JS AST 依赖。请在项目的 js_ast 目录下执行 npm install")
    if result.get("fatal"):
        raise AstSyntaxError(result["fatal"])
    return result


async def find_functions_by_keyword(code: str, keyword: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """在 JS 源码中找出函数名或函数体内含关键词的函数（取最内层函数）

    返回 (函数列表, 解析时记录的语法错误)；每个函数含 name、line（1 起始）、column（0 起始）、source
    """
    result = await _run_node_script(_JS_AST_DIR / "ast_search.js", {"keyword": keyword, "code": code})

    # Babel 的偏移量按 UTF-16 码元计数，str 按码点计数：增补平面字符（如 emoji）占 2 个码元但只占 1 个下标，
    # 不换算的话它后面的函数会被切错位。纯 BMP 字符时两者相等，无需换算
    utf16 = code.encode("utf-16-le", errors="surrogatepass")
    needs_convert = len(utf16) != 2 * len(code)

    def to_index(utf16_pos: int) -> int:
        return len(utf16[: utf16_pos * 2].decode("utf-16-le", errors="surrogatepass"))

    functions = []
    for hit in result.get("hits", []):
        start, end = hit["start"], hit["end"]
        if needs_convert:
            start, end = to_index(start), to_index(end)
        functions.append(
            {"name": hit["name"], "line": hit["line"], "column": hit["column"], "source": code[start:end]}
        )
    return functions, result.get("errors", [])


async def deobfuscate_js(code: str) -> Tuple[str, Dict[str, Any], List[str]]:
    """对 JS 源码做可读化处理（格式化、常量折叠、字面量还原、obj["a"] → obj.a），不改变运行结果

    返回 (处理后的源码, 统计信息, 解析时记录的语法错误)
    """
    result = await _run_node_script(_JS_AST_DIR / "ast_transform.js", {"code": code})
    return result.get("code", ""), result.get("stats", {}), result.get("errors", [])
