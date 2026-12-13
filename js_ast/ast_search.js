// Apider 的 JS AST 解析脚本，供 app/util/ast_util.py 通过 Node 子进程调用。
// 标准输入：{"keyword": "...", "code": "<js 源码>"}（源码可能有几 MB，走标准输入而不走命令行参数）
// 标准输出：{"hits": [...], "errors": [...]}，出错时为 {"missing_dependency": true} 或 {"fatal": "..."}
// 作用：找出函数名或函数体内含关键词的函数（取最内层函数）。依赖见同目录 package.json。
'use strict';

const fs = require('fs');

function output(obj) {
  process.stdout.write(JSON.stringify(obj));
}

let parser;
try {
  parser = require('@babel/parser');
} catch (e) {
  output({ missing_dependency: true, fatal: String(e && e.message) });
  process.exit(0);
}

// 自身就是函数的节点；Babel 里类方法、对象方法直接是函数节点（esprima 里是 MethodDefinition.value）
const FUNC_TYPES = new Set([
  'FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression',
  'ClassMethod', 'ClassPrivateMethod', 'ObjectMethod',
]);
// 值可能是函数的属性节点：对象字面量属性、类字段
const PROPERTY_TYPES = new Set(['ObjectProperty', 'ClassProperty', 'ClassPrivateProperty']);
// 不是 AST 节点的附属字段，遍历时跳过
const SKIP_KEYS = new Set([
  'loc', 'extra', 'comments', 'errors', 'tokens', 'leadingComments', 'trailingComments', 'innerComments',
]);

// 属性名 / 方法名：标识符、私有成员（#x）、字符串或数字键
function keyName(key) {
  if (!key) return '';
  if (key.type === 'Identifier') return key.name || '';
  if (key.type === 'PrivateName') return (key.id && key.id.name) || '';
  if (typeof key.value === 'string' || typeof key.value === 'number') return String(key.value);
  return '';
}

// 可被关键词命中的文本：标识符名、字面量原文、模板串内容
function nodeText(node) {
  const type = node.type;
  if (type === 'Identifier') return node.name || '';
  if (type === 'TemplateElement') {
    return ((node.value && node.value.cooked) || '') + ((node.value && node.value.raw) || '');
  }
  if (type !== 'TemplateLiteral' && type.endsWith('Literal')) {
    if (node.extra && node.extra.raw != null) return String(node.extra.raw);
    return node.value == null ? '' : String(node.value);
  }
  return '';
}

// 推断函数名并记到 names：函数自身的 id、方法名、属性名、变量名、赋值左值
function nameFunction(node, names) {
  const type = node.type;
  if (FUNC_TYPES.has(type)) {
    const name = (node.id && node.id.name) || keyName(node.key);
    if (name) names.set(node, name);
    return;
  }
  if (PROPERTY_TYPES.has(type)) {
    const name = keyName(node.key);
    if (name && node.value && FUNC_TYPES.has(node.value.type)) names.set(node.value, name);
    return;
  }
  if (type === 'VariableDeclarator') {
    if (node.id && node.id.name && node.init && FUNC_TYPES.has(node.init.type)) names.set(node.init, node.id.name);
    return;
  }
  if (type === 'AssignmentExpression') {
    const right = node.right;
    const left = node.left;
    if (right && FUNC_TYPES.has(right.type) && left) {
      const name = left.name || (left.property && (left.property.name != null ? left.property.name : left.property.value));
      if (name != null && name !== '') names.set(right, String(name));
    }
  }
}

// 迭代式先序遍历：压缩代码嵌套很深，递归会爆栈；用哨兵节点在函数的子树遍历完时让函数出栈
function findFunctions(ast, keyword) {
  const names = new Map();
  const hits = new Map();
  const funcStack = [];
  const stack = [ast];
  const END_FUNC = { endOfFunction: true };

  while (stack.length) {
    const node = stack.pop();
    if (node === END_FUNC) {
      funcStack.pop();
      continue;
    }
    if (Array.isArray(node)) {
      for (let i = node.length - 1; i >= 0; i--) stack.push(node[i]);
      continue;
    }
    if (!node || typeof node !== 'object' || typeof node.type !== 'string') continue;

    nameFunction(node, names);
    if (FUNC_TYPES.has(node.type)) {
      funcStack.push(node);
      stack.push(END_FUNC);
    }
    if (funcStack.length && nodeText(node).includes(keyword)) {
      const func = funcStack[funcStack.length - 1];
      if (!hits.has(func)) hits.set(func, true);
    }

    // 栈是后进先出，子节点逆序入栈才能按源码顺序访问
    const children = [];
    for (const key in node) {
      if (SKIP_KEYS.has(key)) continue;
      const value = node[key];
      if (value && typeof value === 'object') children.push(value);
    }
    for (let i = children.length - 1; i >= 0; i--) stack.push(children[i]);
  }

  // 函数名含关键词、但函数体内没有命中的函数也补上
  for (const [func, name] of names) {
    if (name.includes(keyword) && !hits.has(func)) hits.set(func, true);
  }

  return [...hits.keys()].map((func) => ({
    name: names.get(func) || '<anonymous>',
    line: func.loc.start.line, // 1 起始
    column: func.loc.start.column, // 0 起始
    start: func.start, // UTF-16 码元偏移，由 Python 侧换算成字符串下标
    end: func.end,
  }));
}

function main() {
  let input;
  try {
    input = JSON.parse(fs.readFileSync(0, 'utf8'));
  } catch (e) {
    output({ fatal: '输入不是合法 JSON：' + e.message });
    return;
  }

  let ast;
  try {
    ast = parser.parse(String(input.code == null ? '' : input.code), {
      sourceType: 'unambiguous', // 自动区分 script / module
      errorRecovery: true, // 有语法错误也尽量解析，错误收集在 ast.errors
      allowAwaitOutsideFunction: true,
      allowReturnOutsideFunction: true,
    });
  } catch (e) {
    output({ fatal: String((e && e.message) || e) });
    return;
  }

  const hits = findFunctions(ast, String(input.keyword == null ? '' : input.keyword));
  const errors = (ast.errors || []).map(
    (err) => '行 ' + err.loc.line + ' 列 ' + err.loc.column + '：' + (err.reasonCode || '') + ' ' + err.message,
  );
  output({ hits, errors });
}

main();
