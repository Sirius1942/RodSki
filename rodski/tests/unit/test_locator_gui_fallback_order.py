"""v11.13.0 E-7：同一元素的多定位器——先非 GUI 定位器（原 priority 顺序），未命中再用 vision（gui-agent）兜底。"""
from unittest.mock import MagicMock

import pytest

from core.auto_wait import ElementWaitTimeoutError
from core.keyword_engine import KeywordEngine

BBOX_ID = (1, 1, 11, 11)
BBOX_VISION = (100, 100, 120, 120)


def _engine(id_result, vision_result=BBOX_VISION, auto_wait="150"):
    calls = []
    driver = MagicMock()

    def locate_element(loc_type, value):
        calls.append(loc_type)
        if isinstance(id_result, BaseException):
            raise id_result
        return id_result

    driver.locate_element.side_effect = locate_element
    engine = KeywordEngine(driver, global_vars={"DefaultValue": {"AutoWait": auto_wait}})

    def fake_perception(value, loc, driver=None):
        calls.append("vision")
        return vision_result

    engine._locate_by_perception = fake_perception
    return engine, driver, calls


def _info(*locs):
    return {"locations": [dict(type=t, value=v, priority=p) for t, v, p in locs], "locator_mode": "sequential"}


def test_non_gui_hit_never_calls_vision():
    engine, driver, calls = _engine(BBOX_ID)
    info = _info(("vision", "登录按钮", 1), ("id", "login", 2))
    assert engine._wait_bbox(info, driver, engine._new_deadline(), "登录") == BBOX_ID
    assert calls == ["id"]


def test_vision_listed_first_still_tried_after_non_gui():
    """vision 写在前（未显式写 priority）也不先用：非 GUI 定位器整层超时后才兜底。"""
    engine, driver, calls = _engine(None)
    info = _info(("vision", "登录按钮", 1), ("id", "login", 2))
    assert engine._wait_bbox(info, driver, engine._new_deadline(), "登录") == BBOX_VISION
    first_vision = calls.index("vision")
    assert first_vision >= 1 and set(calls[:first_vision]) == {"id"}


def test_unsupported_non_gui_falls_back_immediately():
    engine, driver, calls = _engine(NotImplementedError("gui_agent 驱动不支持 id"), auto_wait="5000")
    info = _info(("id", "login", 1), ("vision", "登录按钮", 2))
    assert engine._wait_bbox(info, driver, engine._new_deadline(), "登录") == BBOX_VISION
    assert calls == ["id", "vision"]


def test_vision_layer_gets_its_own_budget():
    """第一层用掉了传入的 deadline，第二层新开预算（仍能轮询到 vision 命中）。"""
    from core.auto_wait import Deadline

    engine, driver, calls = _engine(None)
    info = _info(("css", "#login", 1), ("vision", "登录按钮", 2))
    assert engine._wait_bbox(info, driver, Deadline(0), "登录") == BBOX_VISION
    assert calls[0] == "css" and "vision" in calls


def test_both_layers_miss_times_out():
    engine, driver, calls = _engine(None, vision_result=None, auto_wait="100")
    info = _info(("id", "login", 1), ("vision", "登录按钮", 2))
    with pytest.raises(ElementWaitTimeoutError):
        engine._wait_bbox(info, driver, engine._new_deadline(), "登录")
    assert calls[0] == "id" and calls[-1] == "vision"


def test_single_layer_unchanged():
    engine, driver, calls = _engine(None)
    info = _info(("vision", "登录按钮", 1))
    assert engine._wait_bbox(info, driver, engine._new_deadline(), "登录") == BBOX_VISION
    assert calls == ["vision"]


def test_explicit_priority_putting_vision_first_is_honored():
    """作者显式 priority 把 vision 排在所有非 GUI 定位器之前：按显式顺序（11.12.0 行为）。"""
    engine, driver, calls = _engine(BBOX_ID)
    info = _info(("vision", "登录按钮", 1), ("id", "login", 2))
    for loc in info["locations"]:
        loc["_has_priority"] = True
    assert engine._wait_bbox(info, driver, engine._new_deadline(), "登录") == BBOX_VISION
    assert calls == ["vision"]


def test_model_parser_location_without_priority_uses_default_order(tmp_path):
    """model.xml 中不写 priority：vision 在前也先试 id（E-7 默认顺序）。"""
    from core.model_parser import ModelParser

    model = tmp_path / "model.xml"
    model.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<models><model name="M"><element name="btn">'
                     '<location type="vision">登录按钮</location><location type="id">login</location>'
                     '</element></model></models>', encoding="utf-8")
    info = ModelParser(str(model)).get_model("M")["btn"]
    engine, driver, calls = _engine(BBOX_ID)
    assert engine._wait_bbox(info, driver, engine._new_deadline(), "btn") == BBOX_ID
    assert calls == ["id"]
