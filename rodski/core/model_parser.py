import xml.etree.ElementTree as ET
import logging
from pathlib import Path
from typing import Dict, List, Optional, Union, Any

from .exceptions import ModelParseError
from .xml_schema_validator import RodskiXmlValidator

logger = logging.getLogger("rodski")

MODEL_TYPE_UI = "ui"
MODEL_TYPE_INTERFACE = "interface"
MODEL_TYPE_DATABASE = "database"
MODEL_TYPE_OTHER = "other"

LEGACY_DRIVER_TYPE_WEB = "web"
LEGACY_DRIVER_TYPE_INTERFACE = "interface"
LEGACY_DRIVER_TYPE_OTHER = "other"
LEGACY_DRIVER_TYPES = {
    LEGACY_DRIVER_TYPE_WEB,
    LEGACY_DRIVER_TYPE_INTERFACE,
    LEGACY_DRIVER_TYPE_OTHER,
    "windows",
    "macos",
    "android",
    "ios",
    # v11.14.0：鸿蒙 HarmonyOS NEXT 手机（hmdriver2，需 rodski[harmony]；SSPEC-010）
    "harmony",
    # 平台无关移动端标记：运行期由 keyword_engine 按 global Platform 解析为 android/ios/harmony
    "mobile",
    # v11.13.0：经 rodski-gui-agent I/O 通道驱动任意 GUI（需 rodski[gui-agent]）
    "gui_agent",
}

# 有效的定位器类型
VALID_LOCATOR_TYPES = [
    # 传统定位器
    "id", "class", "css", "xpath", "text", "tag", "name", "static", "field",
    # 视觉定位器
    "vision", "ocr", "vision_bbox", "vision_image",
    # v11.6.0 页面级属性（A1/C1）
    "page",
    # v11.14.0 鸿蒙控件定位（SSPEC-010 C-3）：desc/description = 控件描述，type = 控件类型
    "desc", "description", "type",
]

# v11.6.0: page 定位类型的合法取值
PAGE_LOCATOR_VALUES = ("url", "title", "path", "dialog")

# 视觉定位器类型集合
VISION_LOCATOR_TYPES = {"vision", "ocr", "vision_bbox", "vision_image"}


class ModelParser:
    def __init__(self, xml_path: str):
        self.xml_path = Path(xml_path)
        logger.info(f"加载模型文件: {self.xml_path}")
        RodskiXmlValidator.validate_file(self.xml_path, RodskiXmlValidator.KIND_MODEL)
        self.tree = ET.parse(self.xml_path)
        self.root = self.tree.getroot()
        self.models = self._parse_models()
        logger.info(f"模型解析完成: 共 {len(self.models)} 个模型")

    def _parse_models(self) -> Dict[str, Dict[str, Dict]]:
        """解析所有模型

        唯一支持的元素定位格式：
            <model name="Login" type="ui">
                <element name="username" type="web">
                    <type>input</type>
                    <location type="id" priority="1">usernameInput</location>
                    <location type="xpath" priority="2">//input[@id='user']</location>
                </element>
            </model>

        Database 格式：
            <model name="OrderQuery" type="database" connection="sqlite_db">
                <query name="list">
                    <sql>SELECT * FROM orders WHERE status = :status LIMIT :limit</sql>
                </query>
            </model>

        解析后每个 model 包含:
            - __model_type__: 模型类型 (ui/interface/database)
            - __auto_capture_type__: type 的 auto_capture 规则
            - __auto_capture_send__: send 的 auto_capture 规则
            - __connection__: database 类型的连接配置名 (仅 database 类型)
            - __queries__: database 类型的查询定义 (仅 database 类型)
            - 其余 key 为元素定义
        """
        models = {}
        seen_model_names = {}  # {name: line_number} for duplicate detection

        for model_node in self.root.findall('model'):
            model_name = model_node.get('name')
            if not model_name:
                continue

            # v11.5.0: 检测同名 model（给出名称与行号）
            model_line = getattr(model_node, 'sourceline', None) or 'unknown'
            if model_name in seen_model_names:
                prev_line = seen_model_names[model_name]
                raise ModelParseError(
                    f"同名 model 重复定义: '{model_name}' "
                    f"(第 {prev_line} 行与第 {model_line} 行)",
                    model_file=str(self.xml_path),
                    model_name=model_name,
                )
            seen_model_names[model_name] = model_line

            model_type = model_node.get('type', '').strip() or None
            elements = {}
            inferred_model_type = None
            inferred_driver_type = (model_node.get('driver_type', '').strip() or None)
            if inferred_driver_type and inferred_driver_type not in LEGACY_DRIVER_TYPES:
                # v11.13.0：未知 driver_type 报错，不再静默按 web 执行
                raise ModelParseError(
                    f"model '{model_name}' 的 driver_type=\"{inferred_driver_type}\" 不支持，"
                    f"可选: {', '.join(sorted(LEGACY_DRIVER_TYPES))}",
                    model_file=str(self.xml_path),
                    model_name=model_name,
                )

            # 如果是 database 类型，解析查询定义
            if model_type == MODEL_TYPE_DATABASE:
                connection = model_node.get('connection', '').strip()
                queries = self._parse_queries(model_node)
                models[model_name] = elements
                models[model_name]['__model_type__'] = MODEL_TYPE_DATABASE
                models[model_name]['__driver_type__'] = None
                models[model_name]['__connection__'] = connection
                models[model_name]['__queries__'] = queries
                models[model_name]['__auto_capture_type__'] = None
                models[model_name]['__auto_capture_send__'] = None
                continue

            # 检测同一 model 内的同名 element
            seen_element_names = {}  # {name: line_number}
            for elem_node in model_node.findall('element'):
                element_name = elem_node.get('name')
                if not element_name:
                    continue

                # v11.5.0: 检测同一 model 内的同名 element
                elem_line = getattr(elem_node, 'sourceline', None) or 'unknown'
                if element_name in seen_element_names:
                    prev_line = seen_element_names[element_name]
                    raise ModelParseError(
                        f"model '{model_name}' 中同名 element 重复定义: '{element_name}' "
                        f"(第 {prev_line} 行与第 {elem_line} 行)",
                        model_file=str(self.xml_path),
                        model_name=model_name,
                    )
                seen_element_names[element_name] = elem_line

                element_info = self._parse_element(elem_node, model_type)
                if element_info:
                    inferred_model_type = inferred_model_type or element_info.get('model_type')
                    elements[element_name] = element_info

            # Parse auto_capture nodes
            auto_capture_type = None
            auto_capture_send = None
            for ac_node in model_node.findall('auto_capture'):
                trigger = ac_node.get('trigger', '')
                fields = []
                for field_node in ac_node.findall('field'):
                    name = field_node.get('name', '')
                    path = field_node.get('path', '')
                    loc_node = field_node.find('location')
                    if path:
                        fields.append({'name': name, 'path': path})
                    elif loc_node is not None:
                        fields.append({'name': name, 'type': loc_node.get('type', 'id'), 'value': loc_node.text or ''})
                if trigger == 'type':
                    auto_capture_type = fields
                elif trigger == 'send':
                    auto_capture_send = fields

            models[model_name] = elements
            models[model_name]['__model_type__'] = model_type or inferred_model_type or MODEL_TYPE_UI
            models[model_name]['__driver_type__'] = inferred_driver_type
            models[model_name]['__auto_capture_type__'] = auto_capture_type
            models[model_name]['__auto_capture_send__'] = auto_capture_send
        return models

    def _parse_element(self, elem_node, declared_model_type: Optional[str] = None) -> Optional[Dict]:
        """解析单个 element 节点。

        唯一支持的格式：<location type="...">value</location> 子元素。
        如果检测到旧版 value/locator 属性格式，抛出 ModelParseError。
        """
        element_name = elem_node.get('name', '<unknown>')

        # 检测已废弃的旧格式属性
        legacy_value = elem_node.get('value')
        legacy_locator = elem_node.get('locator')
        if legacy_value is not None or legacy_locator is not None:
            deprecated_attr = 'value' if legacy_value is not None else 'locator'
            raise ModelParseError(
                f"元素 '{element_name}' 使用了已废弃的定位器格式 ({deprecated_attr} 属性)。"
                f"请迁移为 <location type=\"...\">值</location> 格式",
                model_file=str(self.xml_path),
            )

        raw_type = (elem_node.get('type') or '').strip()
        legacy_driver_type = raw_type if raw_type in LEGACY_DRIVER_TYPES else ''
        type_node = elem_node.find('type')
        child_type = (type_node.text or '').strip() if type_node is not None and type_node.text else ''

        location_nodes = elem_node.findall('location')
        if location_nodes:
            locations = []
            has_explicit_priority = []
            for loc in location_nodes:
                loc_type = loc.get('type', 'id')
                loc_value = (loc.text or '').strip()
                loc_priority_attr = loc.get('priority')
                loc_priority = int(loc_priority_attr) if loc_priority_attr is not None else 1
                # platform 属性可选：android/ios/harmony，缺省为 None（通用，适用所有平台）
                loc_platform = (loc.get('platform') or '').strip() or None
                # v11.6.0 (C2): frame 属性可选，iframe 的 CSS 选择器（多层用 >> 串联）
                loc_frame = (loc.get('frame') or '').strip() or None
                has_explicit_priority.append(loc_priority_attr is not None)
                if loc_type == 'page' and loc_value not in PAGE_LOCATOR_VALUES:
                    raise ModelParseError(
                        f"元素 '{element_name}' 的 <location type=\"page\"> 取值非法: '{loc_value}'。"
                        f"page 定位类型只能是 {' / '.join(PAGE_LOCATOR_VALUES)}，"
                        f"例如 <location type=\"page\">path</location>",
                        model_file=str(self.xml_path),
                    )
                if loc_type == 'page' and loc_frame:
                    raise ModelParseError(
                        f"元素 '{element_name}' 的 <location type=\"page\"> 不能带 frame 属性"
                        f"（页面级属性读取的是顶层页面）",
                        model_file=str(self.xml_path),
                    )
                if loc_type in VISION_LOCATOR_TYPES and loc_frame:
                    raise ModelParseError(
                        f"元素 '{element_name}' 的视觉定位器 <location type=\"{loc_type}\"> 不能带 frame 属性"
                        f"（视觉定位基于整页截图，不区分 iframe）。"
                        f"提示: 去掉 frame，或改用 css/id/xpath 等 DOM 定位器配合 frame",
                        model_file=str(self.xml_path),
                    )
                if loc_type in VALID_LOCATOR_TYPES and loc_value:
                    locations.append({
                        'type': loc_type,
                        'value': loc_value,
                        'priority': loc_priority,
                        'platform': loc_platform,
                        'frame': loc_frame,
                        '_has_priority': loc_priority_attr is not None,
                    })

            locations.sort(key=lambda x: x['priority'])

            # v11.6.0: CORE §2.5.6 page 约束第 2 条——page 不得与其他定位器混用
            if len(location_nodes) > 1 and any(
                    (loc.get('type', 'id') == 'page') for loc in location_nodes):
                raise ModelParseError(
                    f"元素 '{element_name}' 的 <location type=\"page\"> 不能与其他 <location> 混用。"
                    f"提示: page 元素只能有一个 <location type=\"page\">，"
                    f"DOM 元素请单独定义一个 element",
                    model_file=str(self.xml_path),
                )

            # Determine locator mode for multi-location elements
            locator_mode = "sequential"  # default (v6 behavior)
            if len(locations) > 1:
                all_have = all(l['_has_priority'] for l in locations)
                none_have = all(not l['_has_priority'] for l in locations)
                if none_have:
                    locator_mode = "fused"
                elif all_have:
                    priorities = [l['priority'] for l in locations]
                    if len(set(priorities)) == 1:
                        locator_mode = "fused"
                    else:
                        locator_mode = "sequential"
                else:
                    raise ModelParseError(
                        f"元素 '{element_name}' 的 <location> 节点 priority 属性混用"
                        f"（部分有 priority，部分无）。"
                        f"请统一：全部指定不同 priority（顺序回退）或全部不指定（融合裁决）",
                        model_file=str(self.xml_path),
                    )

            if locations:
                primary = locations[0]
                model_type = declared_model_type or self._infer_model_type(legacy_driver_type, primary['type'])
                return {
                    'type': primary['type'],
                    'value': primary['value'],
                    'locator_type': primary['type'],
                    'locator_value': primary['value'],
                    'model_type': model_type,
                    'element_type': child_type or self._infer_element_type(raw_type, primary['type'], model_type),
                    'interfacename': elem_node.get('interfacename', ''),
                    'locations': locations,
                    'locator_mode': locator_mode,
                    # v11.6.0 (C2): 主定位器所在 iframe（None 表示顶层页面）
                    'frame': primary.get('frame'),
                }

        return None

    def _infer_model_type(self, legacy_driver_type: str, locator_type: str) -> str:
        if legacy_driver_type == LEGACY_DRIVER_TYPE_INTERFACE:
            return MODEL_TYPE_INTERFACE
        if locator_type in ('field', 'static'):
            return MODEL_TYPE_INTERFACE
        return MODEL_TYPE_UI

    def _infer_element_type(self, raw_type: str, locator_type: str, model_type: str) -> str:
        if raw_type and raw_type not in LEGACY_DRIVER_TYPES and raw_type not in VALID_LOCATOR_TYPES:
            return raw_type
        if model_type == MODEL_TYPE_INTERFACE:
            if locator_type == 'static':
                return 'static'
            if locator_type == 'field':
                return 'field'
        return ''

    def _parse_queries(self, model_node) -> Dict[str, Dict[str, str]]:
        """解析 database 模型中的 query 定义

        返回格式:
        {
            "list": {
                "sql": "SELECT * FROM orders WHERE status = :status LIMIT :limit",
                "remark": "查询订单列表"
            }
        }
        """
        queries = {}
        for query_node in model_node.findall('query'):
            query_name = query_node.get('name', '').strip()
            if not query_name:
                continue

            sql_node = query_node.find('sql')
            sql = (sql_node.text or '').strip() if sql_node is not None else ''
            remark = query_node.get('remark', '').strip()

            if sql:
                queries[query_name] = {
                    'sql': sql,
                    'remark': remark
                }

        return queries

    def get_element(self, locator: str) -> Optional[Dict]:
        """通过 ModelName.ElementName 格式获取元素定位信息。"""
        if '.' not in locator:
            return None
        model_name, element_name = locator.split('.', 1)
        model = self.models.get(model_name)
        if not model:
            return None
        element = model.get(element_name)
        if not element:
            return None
        return {
            'locator_type': element['locator_type'],
            'locator_value': element['locator_value'],
            'model_type': element.get('model_type', self.get_model_type(model_name)),
            'element_type': element.get('element_type', ''),
            'locations': element.get('locations', []),
            'frame': element.get('frame'),
        }

    def get_auto_capture(self, model_name: str, trigger: str) -> list:
        """返回模型的 auto_capture 规则列表，无则返回空列表"""
        model = self.models.get(model_name, {})
        return model.get(f'__auto_capture_{trigger}__') or []

    def get_model(self, model_name: str) -> Optional[Dict[str, Dict[str, str]]]:
        """获取整个模型的所有元素。"""
        return self.models.get(model_name)

    def get_model_type(self, model_name: str) -> str:
        model = self.models.get(model_name)
        if not model:
            return MODEL_TYPE_UI
        return model.get('__model_type__', MODEL_TYPE_UI)

    def merge_models(self, models: Dict[str, Dict[str, Dict[str, str]]]) -> None:
        """合并运行时注入的模型（如 insert 附带的临时 model 片段）。"""
        for model_name, elements in models.items():
            if model_name not in self.models:
                self.models[model_name] = {'__model_type__': MODEL_TYPE_UI}
            self.models[model_name].update(elements)

    def get_model_driver_type(self, model_name: str) -> str:
        """兼容旧接口：根据模型类型返回主要执行类型。"""
        model = self.models.get(model_name)
        if not model:
            return LEGACY_DRIVER_TYPE_WEB
        driver_type = (model.get('__driver_type__') or '').strip()
        if driver_type in LEGACY_DRIVER_TYPES:
            return driver_type
        if driver_type:
            raise ModelParseError(
                f"model '{model_name}' 的 driver_type=\"{driver_type}\" 不支持，"
                f"可选: {', '.join(sorted(LEGACY_DRIVER_TYPES))}",
                model_file=str(self.xml_path), model_name=model_name,
            )
        model_type = model.get('__model_type__', MODEL_TYPE_UI)
        if model_type == MODEL_TYPE_INTERFACE:
            return LEGACY_DRIVER_TYPE_INTERFACE
        return LEGACY_DRIVER_TYPE_WEB

    @staticmethod
    def is_vision_locator(locator_type: str) -> bool:
        """判断是否是视觉定位器类型。"""
        return locator_type in VISION_LOCATOR_TYPES

    @staticmethod
    def select_locations(
        element_locations: List[Dict[str, Any]],
        current_platform: Optional[str],
    ) -> List[Dict[str, Any]]:
        """按当前平台过滤定位器，并按 priority 升序排序返回。

        过滤规则：
            - location 的 platform 等于 current_platform  → 保留（平台专用）
            - location 的 platform 为 None（未声明）       → 保留（通用，向后兼容）
            - location 的 platform 与 current_platform 不同 → 跳过

        说明：现有不带 platform 属性的 location（platform=None）在任何平台
        下都会保留，行为与改动前一致，保证向后兼容。

        :param element_locations: 元素的 locations 列表（每项含 platform/priority 等）
        :param current_platform: 当前执行平台（如 'android'/'ios'），None 时不做平台过滤
        :return: 过滤后按 priority 升序排序的 location 列表
        """
        selected = []
        for loc in element_locations or []:
            loc_platform = loc.get('platform')
            # 通用定位器（无 platform）始终保留
            if loc_platform is None:
                selected.append(loc)
                continue
            # 未指定当前平台时不做平台过滤，平台专用定位器同样保留
            if current_platform is None or loc_platform == current_platform:
                selected.append(loc)
        return sorted(selected, key=lambda x: x.get('priority', 1))

    def get_locations(self, locator: str) -> List[Dict[str, Union[str, int]]]:
        """获取元素的所有定位器（按 priority 排序）。"""
        element = self.get_element(locator)
        if not element:
            return []
        return element.get('locations', [])

    def get_database_model(self, model_name: str) -> Optional[Dict[str, Any]]:
        """获取 database 类型模型的完整信息

        返回格式:
        {
            "type": "database",
            "connection": "sqlite_db",
            "queries": {
                "list": {
                    "sql": "SELECT ...",
                    "remark": "查询列表"
                }
            }
        }
        """
        model = self.models.get(model_name)
        if not model:
            return None

        model_type = model.get('__model_type__')
        if model_type != MODEL_TYPE_DATABASE:
            return None

        return {
            'type': MODEL_TYPE_DATABASE,
            'connection': model.get('__connection__', ''),
            'queries': model.get('__queries__', {})
        }
