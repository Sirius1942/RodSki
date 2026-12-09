"""RS-011：verify 只断言 page 属性（path / url / dialog）时，自动等待内必须读到页面当前状态。

缺陷（rodski 11.15.0 及以前）：单页应用点击后在异步回调里 ``history.replaceState`` 改地址，
紧接着 ``verify`` 只含 ``<location type="page">path</location>`` 的模型，AutoWait 内每轮读到的
都是跳转前的地址。原因是 ``PlaywrightDriver.get_page_property`` 直接返回 ``page.url``，而 verify
两轮之间只 ``time.sleep``；Playwright 同步 API 只在调用 Playwright 方法时处理浏览器事件，
``page.url`` 是本地缓存属性，不调用任何方法就不会刷新。弹窗文本（``page=dialog``）同理：
弹窗事件要等下一次 Playwright 调用才会派发到处理器。

本文件用真实 headless Chromium + 本地 HTTP 服务复现；浏览器在模块结束时关闭。
"""
from __future__ import annotations

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import MagicMock

import pytest

pytest.importorskip("playwright.sync_api")

try:
    from rodski.core.keyword_engine import KeywordEngine
    from rodski.core.model_parser import ModelParser
    from rodski.drivers.playwright_driver import PlaywrightDriver
except ImportError:  # pragma: no cover - 以 rodski/ 为根运行
    from core.keyword_engine import KeywordEngine
    from core.model_parser import ModelParser
    from drivers.playwright_driver import PlaywrightDriver


# 任意路径都返回同一个页面（单页应用的 history fallback）。
# 按钮回调用 setTimeout 模拟「异步请求返回后 router.replace」，地址变化不伴随任何 DOM 读取。
SPA_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>选择公司</title></head>
<body>
<button id="go" onclick="setTimeout(() => history.replaceState(null, '', '/projects?tab=all'), 300)">进入</button>
<button id="rename" onclick="setTimeout(function(){ document.title = '项目列表'; }, 300)">改标题</button>
<button id="notify" onclick="setTimeout(function(){ alert('已切换公司'); }, 300)">提示</button>
</body></html>
"""

MODEL_XML = """<?xml version="1.0" encoding="UTF-8"?>
<models>
  <model name="SelectCompanyPage" type="ui">
    <element name="go" type="web"><location type="id">go</location></element>
    <element name="rename" type="web"><location type="id">rename</location></element>
    <element name="notify" type="web"><location type="id">notify</location></element>
  </model>
  <model name="PathInfo" type="ui">
    <element name="currentPath" type="web"><location type="page">path</location></element>
  </model>
  <model name="UrlInfo" type="ui">
    <element name="currentUrl" type="web"><location type="page">url</location></element>
  </model>
  <model name="TitleInfo" type="ui">
    <element name="pageTitle" type="web"><location type="page">title</location></element>
  </model>
  <model name="DialogInfo" type="ui">
    <element name="dialog" type="web"><location type="page">dialog</location></element>
  </model>
</models>
"""

ROWS = {
    ("SelectCompanyPage", "GO"): {"go": "click", "rename": "BLANK", "notify": "BLANK"},
    ("SelectCompanyPage", "RENAME"): {"go": "BLANK", "rename": "click", "notify": "BLANK"},
    ("SelectCompanyPage", "NOTIFY"): {"go": "BLANK", "rename": "BLANK", "notify": "click"},
    ("PathInfo_verify", "V1"): {"currentPath": "/projects"},
    ("UrlInfo_verify", "V1"): {"currentUrl": '{"$contains": "/projects?tab=all"}'},
    ("TitleInfo_verify", "V1"): {"pageTitle": "项目列表"},
    ("DialogInfo_verify", "V1"): {"dialog": "已切换公司"},
}

# 失败时最多等 5 秒，足以覆盖 300ms 的异步跳转，又不让复现用例拖太久
AUTO_WAIT_MS = "5000"


class _SpaHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - http.server 约定
        body = SPA_HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # 安静
        pass


@pytest.fixture(scope="module")
def base_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _SpaHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def driver():
    """真实 headless Chromium；模块结束（含失败）一定关闭，避免残留浏览器进程。"""
    drv = PlaywrightDriver(headless=True)
    try:
        try:
            drv._ensure_browser()
        except Exception as e:  # 本机没装 Playwright 浏览器时跳过，而不是误报
            pytest.skip(f"无法启动 headless Chromium: {e}")
        yield drv
    finally:
        drv.close()


@pytest.fixture
def parser(tmp_path):
    p = tmp_path / "model.xml"
    p.write_text(MODEL_XML, encoding="utf-8")
    return ModelParser(str(p))


@pytest.fixture
def engine(driver, parser, base_url):
    data_manager = MagicMock()
    data_manager.get_data.side_effect = lambda table, data_id: dict(ROWS[(table, data_id)])
    gv = {"DefaultValue": {"AutoWait": AUTO_WAIT_MS, "DialogPolicy": "accept"}}
    eng = KeywordEngine(driver, model_parser=parser, data_manager=data_manager, global_vars=gv)
    driver.reset_case_dialog_state()
    driver.set_dialog_policy("accept")
    assert driver.navigate(f"{base_url}/select-company?next=/")
    return eng


class TestVerifyPagePropertyDuringAutoWait:
    def test_verify_path_after_async_replace_state(self, engine):
        assert engine.execute("type", {"model": "SelectCompanyPage", "data": "GO"})
        assert engine.execute("verify", {"model": "PathInfo", "data": "V1"})

    def test_verify_url_after_async_replace_state(self, engine):
        assert engine.execute("type", {"model": "SelectCompanyPage", "data": "GO"})
        assert engine.execute("verify", {"model": "UrlInfo", "data": "V1"})

    def test_verify_title_after_async_change(self, engine):
        assert engine.execute("type", {"model": "SelectCompanyPage", "data": "RENAME"})
        assert engine.execute("verify", {"model": "TitleInfo", "data": "V1"})

    def test_verify_dialog_text_after_async_alert(self, engine):
        assert engine.execute("type", {"model": "SelectCompanyPage", "data": "NOTIFY"})
        assert engine.execute("verify", {"model": "DialogInfo", "data": "V1"})


class TestDriverReadsCurrentPageState:
    def test_path_after_plain_sleep(self, engine, driver):
        """读取前没有任何 Playwright 调用（例如前一步是 wait 关键字）时也要拿到当前地址。"""
        assert engine.execute("type", {"model": "SelectCompanyPage", "data": "GO"})
        time.sleep(1.0)
        assert driver.get_page_property("path") == "/projects"
        assert driver.get_page_property("url").endswith("/projects?tab=all")

    def test_dialog_text_after_plain_sleep(self, engine, driver):
        assert engine.execute("type", {"model": "SelectCompanyPage", "data": "NOTIFY"})
        time.sleep(1.0)
        assert driver.get_page_property("dialog") == "已切换公司"
