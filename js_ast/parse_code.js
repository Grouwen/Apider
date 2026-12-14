// 两个脚本共用的解析入口：解析源码并返回 AST，解析时记录的错误挂在 ast.errors 上。
// 用法：const { parseCode } = require('./parse_code'); const ast = parseCode(parser, code);
'use strict';

const PARSE_OPTIONS = {
  allowAwaitOutsideFunction: true,
  allowReturnOutsideFunction: true,
  // 装饰器和 accessor 字段已在新版 Chrome 落地，Babel 默认不开
  plugins: ['decorators', 'decoratorAutoAccessors'],
};

function parseCode(parser, code) {
  // 先按“自动区分 script / module”正常解析（不容错），绝大多数脚本一次就过。
  // 这一步不能开容错：unambiguous 是先按 module（严格模式）解析、报错了才回退到 script；
  // 开了容错，严格模式下的错误只被记下来、不抛出，回退就不会发生——普通脚本被按严格模式解析，
  // 还会被误报 with、旧式八进制、delete 变量这类“strict mode”错误
  try {
    return parser.parse(code, { ...PARSE_OPTIONS, sourceType: 'unambiguous' });
  } catch (e) {
    // 有解析不了的语法，往下走容错解析
  }

  // 按 script、module 各容错解析一次，取错误少的那个（带 import/export 的脚本按 script 解析错误会更多）
  const recovered = [];
  const failed = [];
  for (const sourceType of ['script', 'module']) {
    try {
      const ast = parser.parse(code, { ...PARSE_OPTIONS, sourceType, errorRecovery: true });
      recovered.push(ast);
    } catch (e) {
      failed.push(e);
    }
  }
  if (recovered.length > 0) {
    recovered.sort((a, b) => (a.errors || []).length - (b.errors || []).length);
    return recovered[0];
  }

  // 容错也解析不了：报在最靠近源码末尾处失败的那次（模块按 script 解析在第一句 import 就失败，那不是真正的原因）
  const furthest = failed.reduce(
    (best, e) => (((e && e.loc && e.loc.index) || 0) > ((best && best.loc && best.loc.index) || 0) ? e : best),
    failed[0],
  );
  throw furthest;
}

module.exports = { PARSE_OPTIONS, parseCode };
