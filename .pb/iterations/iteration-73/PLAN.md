# iteration-73：RS-011 verify page 属性读到跳转前地址（v11.15.1）

**分支**: fix/rs-011-page-url-stale（worktree `~/Projects/rodski-wt/rs-011`，基于 v11.15.0 96053ce）
**来源**: rodski-solution SREQ-013 验收 ACC-CC-CO-011（用例中心 company_rbac）发现的缺陷 RS-011，报告见 `rodski-system-test` `bugs/rodski/RS-011-page-path-stale-during-verify-wait.md`（sreq013 分支）
**授权**: Owner 2026-12-09「这次允许改 rodski，在本会话修 RS-011」——只限此缺陷；推送、tag、PyPI、合入 main 另行确认
**状态**: 已在功能分支本地提交，未推送、未发布

## 问题与原因

- verify 只含 `<location type="page">path|url</location>` 时，SPA 点击后异步 `history.replaceState`，AutoWait 内每轮读到旧地址。
- `PlaywrightDriver.get_page_property` 直接返回 `page.url`（Playwright 本地缓存）；verify 两轮之间 `Deadline.sleep_round` → `time.sleep`。同步 API 只在调用 Playwright 方法期间处理事件，不调用就不刷新。
- 同类：`page=dialog` 读 `_last_dialog_text`，延迟弹窗的事件同样派发不到 `_on_dialog`。`title` 用 `page.title()`（本身是往返调用）不受影响。
- 其他驱动：只有 PlaywrightDriver 实现 `get_page_property`（Selenium 驱动已不存在；Appium / 鸿蒙 / 桌面驱动没有 page 定位，每次读取都是远端调用，无本地缓存问题）。

## 修复做法

- 选「读取点修复」：`url` / `path` 改为 `page.evaluate("() => location.href")`，失败（导航中上下文销毁等）回退 `page.url`；`dialog` 读取前先往返一次（无页面时不启动浏览器）。
- 未改 verify 轮询间隔（`page.wait_for_timeout` 代替 `time.sleep`）：那只覆盖 verify 循环，`get` 关键字或 `wait` 关键字之后的首次读取仍是旧值；且 `Deadline` 属于与驱动无关的引擎层，注入驱动专用 sleep 会增加耦合。读取点修复对所有调用方都成立。
- 关键字语义、`result.xsd`、17 个关键字不变。

## 测试

| 测试 | 修复前 | 修复后 |
|---|---|---|
| `tests/integration/test_rs011_page_property_refresh.py`（真实 headless Chromium，6 例） | 5 失败（title 通过） | 6 通过 |
| `tests/unit/test_v116_verify_assertions.py` 新增 4 例 | 2 失败 | 全部通过 |
| 全量 `cd rodski && python3 selftest.py` | — | 3389 passed、2 skipped、1 xfailed、1 failed（`test_import_identity::test_dotted_sys_path_entry_still_aliases`：本机 editable 安装指向主 checkout，worktree 内必失败；未改动的 origin/main 在同一 worktree 同样失败，主 checkout 通过，与本修复无关） |

浏览器由模块级 fixture 在 `finally` 中 `close()`；测完核对无本测试残留的 headless_shell 进程。

## 验收（待做）

- 本地分支 wheel 重跑 SREQ-013 ACC-CC-CO-011 / ACC-CC-BP-006 / 工厂 ACC-CO-011 时可去掉 `GONE` 绕过校验验证；`rodski-system-test` 是否补 rodski-demo 验收用例由 Owner 决定。
