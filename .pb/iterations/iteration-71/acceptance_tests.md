# iteration-71 验收用例（REQ-019）

真实执行验收写在 `../rodski-system-test`。下表为 rodski 侧需满足的可观察行为；HM-01～HM-12 需要鸿蒙 NEXT 真机（或模拟器）+ hdc + `rodski[harmony]`，**本迭代均未执行**。

| ID | 场景 | 输入 | 期望 |
|---|---|---|---|
| HM-01 | 启动应用 | `navigate app://harmony/<bundle>/EntryAbility`；再测省略 ability | 应用启动到指定 / 主 Ability |
| HM-02 | 应用未安装 | 不存在的 bundleName | 失败，信息含 bundleName 与设备号 |
| HM-03 | 定位类型 | 同一页面分别用 id / text / desc / type / xpath 点击 | 全部命中；`css=` 报「鸿蒙不支持的定位类型」 |
| HM-04 | 中文输入 | `type` 输入框写中文 | 输入框内容正确（R-3） |
| HM-05 | verify / get | 读取 text 为空、description 有值的控件 | 取到 description |
| HM-06 | 按键 | key_press BACK / HOME / ENTER | 返回 / 回桌面 / 回车生效 |
| HM-07 | AutoWait | 元素延迟 3s 出现，AutoWait=10000 | 通过；元素不存在时约 10s 后失败 |
| HM-08 | 设备选择 | 单台不填 UDID；两台不填；指定离线设备号 | 自动选用；报错列出在线设备号；报错列出在线设备号 |
| HM-09 | 缺依赖 | 未装 hmdriver2；hdc 不在 PATH 但设了 HM_SDK_HOME；都没有 | 提示 `pip install 'rodski[harmony]'`；正常运行；提示 hdc 安装 |
| HM-10 | gui_step 混用 | test_step → gui_step（`gui_agent.platform=harmony`，不填 serial）→ test_step | gui_step 在同一台设备执行；其后定位器步骤正常（如连接失效，日志有「已自动重连」） |
| HM-11 | 视觉定位 / 截图 | `vision` 定位器；失败截图 | 截图为 PNG、坐标正确；安全窗口截图表现记录（R-5） |
| HM-12 | rodski queue | `rodski queue ... --platform harmony` | 用 hdc 发现设备并分配 |
| HM-13 | 回归 | Android / iOS / Web 现有用例 | 行为不变（`Mobile.Platform` 填错值时改为报「不支持的平台」） |
