/**
 * Loomy 浏览器引导登录（由 `python3 bin/run.py login` 调用 ego-browser 执行）
 *
 * 本文件没有 shebang：它以 -e 载荷形式送进 ego，而 `#!` 开头会让 Node 的求值
 * 退化成普通脚本，导致 `await` 被当成标识符（实测 “await is not defined”）。
 *
 * 调用形状：ego-browser 不接受脚本路径，只认 `-e` 或管道 stdin。
 *   ego-browser nodejs --session loomy-login --timeout-ms 60000 -e <本文件内容>
 * 为什么用 -e：管道 stdin 的载荷会被当作普通脚本求值，里面用不了顶层 await
 * （会报 "await is not defined"）。
 *
 * 三个相位，共用同一个 `--session` 运行时：
 *   open   打开官方网页版登录页，立即返回；用户在页面里自己登录
 *   read   用户确认登录后，读取页面自身 localStorage 中指定键的值
 *   close  关闭本次页面并回收任务空间（尽力而为）
 *
 * 资源回收：`close` 与 `read` 结束时调 `space.finish({ keep: [] })`。ego 的
 * TaskSpace 会把名字留在运行时里，页面关掉空间仍在，跑一次残留一个。`open`
 * 相位**不能**回收——那个页面要留给用户登录；中断留下的空间由 Python 侧按
 * pending 记录在下一次运行时回收。
 *
 * 作用域与输出方式（都是实测出来的约束）：
 *   1. 同一个 --session 运行时是长期存活的求值上下文，顶层 const 在第二次调用时
 *      会报 "Identifier has already been declared"，所以逻辑放在函数里。
 *   2. 但裸写 IIFE 的话 promise 没人 await，进程会在完成前退出；ego 只等待顶层
 *      await。于是统一写成 `await (async () => { ... })();`。
 *   3. ego 的求值上下文在 await 之后会吞掉 stdout，所以报告走 CFG.report 文件，
 *      文件是唯一事实来源；stdout 只作尽力而为的附带输出。
 *
 * 它绝不做什么（与 SKILL.md / AGENTS.md 条款一一对应）：
 *   - 不读 cookie：宿主对“通过 CDP 读取 cookie”的调用设有安全闸门，会直接报
 *     "Reading cookies is not allowed"。本项目遵守该策略，不以任何方式绕过
 *     （不换 CDP 域、不 hook 页面请求、不读磁盘 cookie 库）。本文件不含任何
 *     cookie 读取调用，也不访问浏览器的 cookie 接口。
 *   - 不读、不填、不提交任何登录表单字段（手机号框 / 验证码框 / 提交按钮）。
 *   - 不轮询、不探测登录状态：是否已登录完全由用户显式确认决定。
 *   - 不自建登录页、不起本地 HTTP 服务、不做代理页或套壳页。
 *   - 键名未知时不遍历取值：只回报 localStorage 的键名列表（不含任何值、
 *     长度或前缀），由用户指定正确键名后重跑。
 *   - 不访问其他标签页、其他 profile、其他浏览器实例，不跨 origin。
 *
 * 报告协议（写入 CFG.report，session 值只写 CFG.out，权限 0600）：
 *   {"ok": true, "phase": "open"|"read"|"close"}
 *   {"ok": false, "reason": "key_not_found"|"sdk_missing"|"runner_failed", "keys": ["..."]}
 */

await (async () => {
  const CFG = __CFG__;
  const fs = await import("node:fs/promises");

  // 唯一的事实来源：报告文件。stdout 只作尽力而为的附带输出。
  const report = async (payload) => {
    try {
      await fs.writeFile(CFG.report, JSON.stringify(payload), { mode: 0o600 });
    } catch (error) {
      /* 报告写不出去时 python 侧会判为 runner_failed */
    }
    try {
      process.stdout.write(JSON.stringify(payload) + "\n");
    } catch (error) {
      /* stdout 被吞掉也无所谓 */
    }
  };

  // 只取键名，不取任何 value。
  const listKeyNames = async (page) => {
    const names = await page.evaluate(() => {
      try {
        return Object.keys(window.localStorage);
      } catch (error) {
        return [];
      }
    });
    return (names || [])
      .filter((name) => typeof name === "string")
      .slice(0, CFG.maxKeys);
  };

  if (typeof taskSpace !== "function") {
    await report({ ok: false, reason: "sdk_missing" });
    return;
  }

  let space = null;
  let page = null;
  try {
    // 本次自己的运行时与页面，不碰用户已有标签页。
    // ego-browser 的 taskSpace(name) 取字符串名；同名空间在同一会话内复用，
    // 因此 open 与 read 两个相位落在同一个运行时里。
    space = await taskSpace(CFG.sessionId);
    // 新空间一定带 p1；若 p1 被之前的操作关掉，pages() 会为空，此时新建一个。
    const existing = await space.pages();
    if (existing && existing.length > 0) {
      page = existing[0];
    } else if (typeof space.newPage === "function") {
      page = await space.newPage();
    } else {
      page = space.page("p1");
    }
  } catch (error) {
    await report({ ok: false, reason: "runner_failed" });
    return;
  }

  // 回收本次任务空间。ego 的 TaskSpace 是先注册名字再挂页面的：页面 close 掉以后
  // 空间名仍留在运行时里，跑一次留一个。`finish({ keep: [] })` 连空间一起收掉。
  // open 相位故意不调用——那个页面要留给用户在里面自己登录，收早了流程就断了；
  // 中断留下的空间由 python 侧下次运行时按 pending 记录回收。
  const finishSpace = async () => {
    try {
      if (space && typeof space.finish === "function") {
        await space.finish({ keep: [] });
      }
    } catch (error) {
      /* 回收失败不影响本次结果 */
    }
  };

  if (CFG.phase === "close") {
    try {
      if (page && typeof page.close === "function") {
        await page.close();
      }
    } catch (error) {
      /* 关闭失败不影响结果 */
    }
    await finishSpace();
    await report({ ok: true, phase: "close" });
    return;
  }

  try {
    await page.goto(CFG.url);
  } catch (error) {
    await report({ ok: false, reason: "runner_failed" });
    return;
  }

  if (CFG.phase === "open") {
    await report({ ok: true, phase: "open" });
    return;
  }

  if (!CFG.key) {
    await finishSpace();
    await report({ ok: false, reason: "key_not_found", keys: await listKeyNames(page) });
    return;
  }

  const value = await page.evaluate((key) => {
    try {
      return window.localStorage.getItem(key);
    } catch (error) {
      return null;
    }
  }, CFG.key);

  if (!value) {
    await finishSpace();
    await report({ ok: false, reason: "key_not_found", keys: await listKeyNames(page) });
    return;
  }

  // 0600 创建；值不经过 stdout，也不进 argv 或环境变量。
  await fs.writeFile(CFG.out, String(value), { mode: 0o600 });
  await finishSpace();
  await report({ ok: true, phase: "read" });
})();
