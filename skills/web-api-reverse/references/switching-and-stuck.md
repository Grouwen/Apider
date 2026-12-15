# 切换、熔断与卡壳

**熔断条件**（满足任一即放弃当前路径）：

- 返回代码为空或无意义
- 指向 `chunk-vendors` / `common` 等公共 bundle
- 同一 script 失败 ≥2 次
- **代码平均行长度 > 500 或变量名为无意义单字母**
- **同一 script 内 search_js_by_keyword 超过 2 次仍未定位到参数构造逻辑**
- **同一 script 的 operate_script type=code 累计 ≥ 4 次**

**熔断后**：立即切换至 add_hook 动态拦截，禁止在同一 script 内继续搜索。

**强制切换规则**：**Hook 优先于搜索**——看到压缩代码时，add_hook 的 ROI 远高于 search_js_by_keyword。出现下列任一情况时，**必须立即调用 add_hook（或等效动态工具），禁止继续静态搜索**：

1. 同一目标在业务代码中搜索失败 ≥2 次；
2. 目标 script 为压缩/混淆代码（行长度 > 500 或变量名无意义）；
3. 参数为 32 位/40 位/64 位十六进制字符串（疑似 MD5/SHA1/SHA256）但源码中搜不到算法名；
4. 请求头含 `Authorization: Basic` 或 `Bearer` 但无法直接定位到赋值点；
5. 已知组件/库但仍在压缩文件中搜索关键字；
6. 同一 script 的 `operate_script type=code` 累计 ≥ 4 次仍未拿到关键信息。

**切换后目标**：不再试图「读懂代码」，改为「拦截请求，观察参数在发送前的最终形态」。**判定为黑盒路径后，禁止在同一 script 内继续使用 search_js_by_keyword。违反此规则视为分析失败。**

**已知组件快速识别（降维打击）**：在发起任何深度分析前，先检查是否为已知组件/库。

- **CDN 路径匹配**：
  - `cdn.jsdelivr.net/npm/gitalk` → Gitalk
  - `cdn.jsdelivr.net/npm/valine` → Valine
  - `unpkg.com/axios` → Axios
  - `g.alicdn.com/sd/ncpc/nc.js` → 阿里云盾滑块
  - `static.geetest.com` → 极验
- **请求特征匹配**：请求 `api.github.com/repos/*/issues?labels=Gitalk,*` → 100% 确定为 Gitalk
- **加密库特征匹配**：
  - 文件名含 `SM4` / `sm-crypto` → 国密 SM4
  - 文件名含 `JSEncrypt` / `jsencrypt` → RSA
  - 全局变量 `CryptoJS` → CryptoJS 系列
- **处理策略**：一旦识别为已知标准库/组件：
  1. 直接检索该组件的官方文档/源码中关于参数构造的说明
  2. 提取页面中该组件的初始化配置（`new Gitalk({...})` / `new JSEncrypt()` 等）
  3. **禁止**在压缩后的组件文件内做关键字搜索
  4. 对于加密库：仅需确认调用入口 + 密钥来源 + 输出格式，不逆向库内部实现

**错误处理降级梯度**：卡壳时按此梯度逐级尝试，禁止横向切到浏览器兜底。

```
梯度 0: 重新查经验库 → 是否漏掉了已知组件？
梯度 1: 检查手头已抓的证据 → 已抓的请求/Hook 日志是否已充分利用？
梯度 2: 换 Hook 模式 → XHR / fetch / axios 切换拦截点
梯度 3: 点对点 add_hook → 针对具体函数路径拦截
梯度 4: 页面内执行验证 → 读取 window 变量、配置对象
梯度 5: 合法出口 → 写"卡在哪 / 已知什么 / 需要什么"的报告
```

- **禁止**跳过中间梯度直接盲猜候选值或暴力枚举。
- **每次降级前自检**：检查 Early Stop 预算红线（见 facts-and-stop.md）是否已触发。若已触发，跳到梯度 5 直接出报告。
- **想放弃时先回查 Checklist**（references/startup-checklist.md）：绝大多数"想放弃"的场景，是违反了强制切换规则或漏读了已知组件。
