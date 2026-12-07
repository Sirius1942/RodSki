<!-- 自动生成 from rodski/docs/TEST_CASE_WRITING_GUIDE.md  请勿手工编辑 -->

## 附录：关键字速查清单

下列 **`action` 取值**与 `rodski/schemas/case.xsd` 中 **`ActionType` 枚举**一致：共 18 个枚举值 = 17 个关键字 + 兼容项 `check`（语义上等同 `verify`）。

### A. UI 与通用

| 关键字 | 用途 |
|--------|------|
| `navigate` | 导航到 URL（无浏览器时自动创建） |
| `launch` | 启动桌面应用：`launch <Desktop模型> <DataID>`（数据行写 `app_path` / `app_name`）；移动端模型数据行写 `app_package` / `bundle_id` / `bundle_name`，可选 `restart` / `clear_data`（v11.15.0）；Web 模型或 model 为空时只接受 http(s) URL，等同 `navigate` |
| `close` | 关闭浏览器 |
| `type` | UI 批量输入（PC/移动端统一） |
| `verify` | 批量验证（UI + 接口 + DB）；UI 模型自动重试到期望值，支持 `$count` / `$exists` / `$visible` 等原生断言（v11.6.0） |
| `check` | 与 `verify` 等价（XSD 枚举中的兼容项） |
| `assert` | 图片 / 视频视觉断言（`type=image\|video`、`reference`、`threshold` 默认 0.8）；值断言请用 `verify` |
| `wait` | 等待指定秒数（固定等待；等异步结果请直接 `verify`） |
| `evaluate` | 执行 JS（仅 Web，逃生舱；`file:` 引用 `fun/js/*.js`） |
| `upload_file` | 上传文件 |
| `clear` | 清空输入框 |
| `get_text` | 已废弃，请改用 `get` |
| `get` | 三模式取值：model+DataID → 模型元素文本（推荐）；CSS 选择器 → UI 元素文本（低级补充）；变量名 → 命名变量读取 |
| `screenshot` | 手动截图 |

### B. 接口关键字

| 关键字 | 用途 |
|--------|------|
| `send` | 发送接口请求（模型 + 数据），响应含 status + body |

### C. 数据与高级关键字

| 关键字 | 用途 |
|--------|------|
| `set` | 设置变量 |
| `DB` | 执行数据库操作（query/execute） |
| `run` | 沙箱执行 Python 代码，stdout → Return |

> UI 原子动作（click、select 等）**不是**独立 `action`，而是写在数据表 `field` 值中，由 `type` 批量模式识别（见 [5.4](#54-批量输入时的特殊值)）。  
> 接口测试通过 `send` + `verify`（或 `check`）完成，与 UI 的 `type` + `verify` 对称。

---
