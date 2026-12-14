// Apider 的 JS 可读化脚本，供 app/util/ast_util.py 通过 Node 子进程调用。
// 标准输入：{"code": "<js 源码>"}
// 标准输出：{"code": "<可读化后的源码>", "stats": {...}, "errors": [...]}；出错时为 {"missing_dependency": true} 或 {"fatal": "..."}
// 只做不改变运行结果的静态处理：格式化、常量折叠、字面量还原（"\x61" → "a"、0x1f → 31）、obj["a"] → obj.a。
// 不解密字符串数组、不还原控制流。依赖见同目录 package.json。
//
// 解析和生成都放在栈很大的工作线程里做：二者都是递归实现，默认约 1MB 的栈在嵌套上千层时就会溢出。
'use strict';

const fs = require('fs');
const { isMainThread, parentPort, workerData, Worker } = require('worker_threads');
const { parseCode } = require('./parse_code');

// 工作线程的栈大小（MB），足以处理两万层嵌套
const WORKER_STACK_MB = 64;

const GENERATE_OPTIONS = {
  compact: false, // 格式化成多行
  jsescOption: { minimal: true }, // 中文等非 ASCII 字符原样输出，不转成 \uXXXX
};

// 不是 AST 节点的附属字段，遍历时跳过
const SKIP_KEYS = new Set([
  'loc', 'extra', 'comments', 'errors', 'tokens', 'leadingComments', 'trailingComments', 'innerComments',
]);

// 合法的标识符名（ES 规范：ID_Start 开头，后面跟 ID_Continue 或连接符）。
// 属性访问不限制保留字，所以 default、class 这类也可以写成 obj.default
const IDENTIFIER_NAME = /^[$_\p{ID_Start}][$\u200C\u200D\p{ID_Continue}]*$/u;

function output(obj) {
  process.stdout.write(JSON.stringify(obj));
}

function isNode(value) {
  return value !== null && typeof value === 'object' && typeof value.type === 'string';
}

// 字面量 → JS 值。只认字面量节点，不去解析标识符：常量的值可能受暂时性死区或重新赋值影响
function literalValue(node) {
  switch (node.type) {
    case 'StringLiteral':
    case 'NumericLiteral':
    case 'BooleanLiteral':
      return { ok: true, value: node.value };
    case 'NullLiteral':
      return { ok: true, value: null };
    default:
      return { ok: false, value: undefined };
  }
}

// 值 → 字面量节点。非有限数与 -0 返回 null：它们写不成普通的数字字面量，折叠后反而要让代码依赖全局的 NaN / Infinity
function toLiteralNode(value) {
  if (typeof value === 'number') {
    if (!Number.isFinite(value) || Object.is(value, -0)) return null;
    return { type: 'NumericLiteral', value };
  }
  if (typeof value === 'string') return { type: 'StringLiteral', value };
  if (typeof value === 'boolean') return { type: 'BooleanLiteral', value };
  if (value === null) return { type: 'NullLiteral' };
  return null;
}

const BINARY_FOLD = new Map([
  ['+', (a, b) => a + b],
  ['-', (a, b) => a - b],
  ['*', (a, b) => a * b],
  ['/', (a, b) => a / b],
  ['%', (a, b) => a % b],
  ['**', (a, b) => a ** b],
  ['<<', (a, b) => a << b],
  ['>>', (a, b) => a >> b],
  ['>>>', (a, b) => a >>> b],
  ['&', (a, b) => a & b],
  ['|', (a, b) => a | b],
  ['^', (a, b) => a ^ b],
  ['==', (a, b) => a == b],
  ['!=', (a, b) => a != b],
  ['===', (a, b) => a === b],
  ['!==', (a, b) => a !== b],
  ['<', (a, b) => a < b],
  ['<=', (a, b) => a <= b],
  ['>', (a, b) => a > b],
  ['>=', (a, b) => a >= b],
]);

const UNARY_FOLD = new Map([
  ['-', (v) => -v],
  ['+', (v) => +v],
  ['!', (v) => !v],
  ['~', (v) => ~v],
]);

// 能被常量折叠的表达式 → 替换后的节点；不折叠时返回 null
function foldNode(node) {
  if (node.type === 'BinaryExpression') {
    const fold = BINARY_FOLD.get(node.operator);
    const left = literalValue(node.left);
    const right = literalValue(node.right);
    if (!fold || !left.ok || !right.ok) return null;
    return toLiteralNode(fold(left.value, right.value));
  }
  if (node.type === 'UnaryExpression') {
    const fold = UNARY_FOLD.get(node.operator);
    const argument = literalValue(node.argument);
    if (!fold || !argument.ok) return null;
    return toLiteralNode(fold(argument.value));
  }
  return null;
}

// 这些位置上的表达式必须是引用（赋值目标、自增自减、delete、for-in/of 的左值），不能被替换成字面量
function isReferencePosition(frame) {
  const parent = frame.parent;
  return (
    (parent.type === 'AssignmentExpression' && frame.key === 'left') ||
    parent.type === 'UpdateExpression' ||
    (parent.type === 'UnaryExpression' && parent.operator === 'delete') ||
    ((parent.type === 'ForInStatement' || parent.type === 'ForOfStatement') && frame.key === 'left')
  );
}

// 迭代式的后序遍历：子节点先于父节点处理，所以常量折叠是由内往外进行的。
// 不用 @babel/traverse：它是递归实现，嵌套约 2000 层就栈溢出，还会为这几项用不到作用域的变换做一遍作用域分析
function transform(ast, stats) {
  // 程序体/函数体开头的表达式语句：若被折叠成字符串字面量，就会被当成指令（如 "use strict"）而改变语义
  const directivePositions = new Set();
  const stack = [{ node: ast, parent: null, key: '', index: -1, expanded: false }];

  while (stack.length) {
    const frame = stack[stack.length - 1];
    const node = frame.node;

    if (!frame.expanded) {
      frame.expanded = true;
      const first = (node.type === 'Program' || node.type === 'BlockStatement') && node.body[0];
      if (first && first.type === 'ExpressionStatement') directivePositions.add(first);

      // 带括号的字符串语句（如 ("use strict");）不是指令，但生成器会省掉括号、让它变成真指令，所以把括号补成节点保住
      const expression = node.expression;
      if (node.type === 'ExpressionStatement' && expression.type === 'StringLiteral' && expression.extra && expression.extra.parenthesized) {
        node.expression = { type: 'ParenthesizedExpression', expression };
      }

      const children = [];
      for (const key in node) {
        if (SKIP_KEYS.has(key)) continue;
        const value = node[key];
        if (Array.isArray(value)) {
          for (let i = 0; i < value.length; i++) {
            if (isNode(value[i])) children.push({ node: value[i], parent: node, key, index: i });
          }
        } else if (isNode(value)) {
          children.push({ node: value, parent: node, key, index: -1 });
        }
      }
      // 栈是后进先出，子节点逆序压栈才能按源码顺序处理
      for (let i = children.length - 1; i >= 0; i--) stack.push(Object.assign(children[i], { expanded: false }));
      continue;
    }

    stack.pop();
    if (node.type === 'NumericLiteral' || node.type === 'StringLiteral') {
      // 去掉原文（0x1f、1e3、"\x61" 等），让生成器按值输出。字符串有一个例外：
      // 程序体/函数体开头的字符串语句是靠转义才没被当成指令的（如 "use\x20strict"），按值输出会变成真正的指令
      const keepRaw = node.type === 'StringLiteral' && directivePositions.has(frame.parent);
      if (node.extra && !keepRaw) {
        delete node.extra.raw;
        delete node.extra.rawValue;
      }
    } else if (node.type === 'MemberExpression' || node.type === 'OptionalMemberExpression') {
      if (node.computed && node.property.type === 'StringLiteral' && IDENTIFIER_NAME.test(node.property.value)) {
        node.computed = false;
        node.property = { type: 'Identifier', name: node.property.value };
        stats.dot += 1;
      }
    } else {
      const replacement = foldNode(node);
      const becomesDirective = directivePositions.has(frame.parent) && replacement && replacement.type === 'StringLiteral';
      if (replacement && !becomesDirective && !isReferencePosition(frame)) {
        // 折叠会把整个子树换成字面量，挂在原来这些节点上的注释要一并带走，否则就丢了
        const comments = gatherComments(node);
        if (comments.length) replacement.leadingComments = comments;
        if (frame.index >= 0) frame.parent[frame.key][frame.index] = replacement;
        else frame.parent[frame.key] = replacement;
        stats.folded += 1;
      }
    }
  }
}

// 收集节点及其所有子孙节点上的注释（如 1 /* c */ + 2 里的注释挂在子节点 1 上）。
// 全部放到 leadingComments 上：行注释后面必须换行才安全，放在尾部时生成器可能让它紧贴着后面的代码
function gatherComments(node) {
  const comments = [];
  const seen = new Set();
  const stack = [node];
  while (stack.length) {
    const current = stack.pop();
    const attached = [
      ...(current.leadingComments || []),
      ...(current.innerComments || []),
      ...(current.trailingComments || []),
    ];
    for (const comment of attached) {
      if (!seen.has(comment)) {
        seen.add(comment);
        comments.push(comment);
      }
    }

    const children = [];
    for (const key in current) {
      if (SKIP_KEYS.has(key)) continue;
      const value = current[key];
      if (Array.isArray(value)) {
        for (let i = 0; i < value.length; i++) {
          if (isNode(value[i])) children.push(value[i]);
        }
      } else if (isNode(value)) {
        children.push(value);
      }
    }
    for (let i = children.length - 1; i >= 0; i--) stack.push(children[i]);
  }
  return comments;
}

// 生成器会把孤立代理对（如源码里的 "\ud800"）按原字符输出，这样的文本没法按 UTF-8 落盘。
// 改写成 \uXXXX 转义：在字符串、正则、模板串里都与原字符等价。成对的代理项（如 emoji）保持原样
function escapeLoneSurrogate(chars) {
  return chars.length === 2 ? chars : '\\u' + chars.charCodeAt(0).toString(16);
}

function readable(code) {
  let parser;
  let generate;
  try {
    parser = require('@babel/parser');
    generate = require('@babel/generator').default;
  } catch (e) {
    return { missing_dependency: true, fatal: String((e && e.message) || e) };
  }

  const ast = parseCode(parser, code);
  const stats = { folded: 0, dot: 0 };
  transform(ast, stats);
  // 先匹配成对的代理项并原样保留，剩下的才是孤立代理对
  const result = generate(ast, GENERATE_OPTIONS, code).code.replace(
    /[\uD800-\uDBFF][\uDC00-\uDFFF]|[\uD800-\uDFFF]/g,
    escapeLoneSurrogate,
  );
  // 行数不含末尾换行符后面的空行
  const countLines = (text) => (text ? text.replace(/\n$/, '').split('\n').length : 0);

  return {
    code: result,
    stats: {
      ...stats,
      lines_before: countLines(code),
      lines_after: countLines(result),
    },
    errors: (ast.errors || []).map(
      (err) => '行 ' + err.loc.line + ' 列 ' + err.loc.column + '：' + (err.reasonCode || '') + ' ' + err.message,
    ),
  };
}

if (isMainThread) {
  // 主线程：读标准输入，把活交给大栈的工作线程，再把结果写到标准输出
  let input = null;
  try {
    input = JSON.parse(fs.readFileSync(0, 'utf8'));
  } catch (e) {
    output({ fatal: '输入不是合法 JSON：' + e.message });
  }

  if (input) {
    const worker = new Worker(__filename, {
      workerData: { code: String(input.code == null ? '' : input.code) },
      resourceLimits: { stackSizeMb: WORKER_STACK_MB },
    });
    let responded = false;
    worker.on('message', (result) => {
      responded = true;
      output(result);
    });
    worker.on('error', (e) => {
      responded = true;
      output({ fatal: '处理脚本的线程异常退出：' + ((e && e.message) || e) });
    });
    worker.on('exit', (code) => {
      if (!responded && code !== 0) {
        responded = true;
        output({ fatal: '处理脚本的线程异常退出（exit=' + code + '）' });
      }
    });
  }
} else {
  // 工作线程
  try {
    parentPort.postMessage(readable(workerData.code));
  } catch (e) {
    parentPort.postMessage({ fatal: e instanceof RangeError ? '代码嵌套过深，超出处理能力' : String((e && e.message) || e) });
  }
  parentPort.close();
}
