"""Case XML 解析器 - 三阶段多步骤用例结构

从 case/*.xml 解析测试用例。每个 <case> 含：
  pre_process（可选）→ test_case（必选，且恰有一个容器）→ post_process（可选）
各阶段内为多个 <test_step> / <business_call> / <gui_step>（v11.13.0）。
v11.13.0：<case> 可带 <description format="markdown">；test_case 可以没有步骤，
但"有步骤或有描述"二者至少其一。

XML 格式参见 schemas/case.xsd。
"""
import xml.etree.ElementTree as ET
import logging
from pathlib import Path
from typing import Dict, List, Any, Optional

from .case_discovery import discover_case_files, resolve_module_dir, relative_case_file
from .exceptions import CaseParseError, DuplicateCaseIdInFileError, RoamUnsupportedCaseError
from .xml_schema_validator import RodskiXmlValidator

logger = logging.getLogger("rodski")


class CaseParser:
    def __init__(self, case_path: str):
        """初始化 Case 解析器

        Args:
            case_path: case XML 文件路径，或 case/ 目录路径（递归加载目录下所有 XML）
        """
        self.case_path = Path(case_path)
        self._cases: List[Dict[str, Any]] = []
        # v11.5.0：case 目录支持任意多级嵌套。case_file（相对模块 case/ 的
        # POSIX 路径）需要知道模块目录，从传入路径用 resolve_module_dir 推导。
        self._module_dir = resolve_module_dir(self.case_path)
        logger.debug(f"初始化 CaseParser: path={case_path}")

    def parse_cases(self) -> List[Dict[str, Any]]:
        """解析所有用例，返回用例列表"""
        self._cases = []

        if self.case_path.is_dir():
            for xml_file in discover_case_files(self.case_path):
                self._cases.extend(self._parse_file(xml_file))
        elif self.case_path.is_file():
            self._cases = self._parse_file(self.case_path)
        else:
            logger.error(f"用例路径不存在: {self.case_path}")
            raise FileNotFoundError(f"用例路径不存在: {self.case_path}")

        logger.info(f"解析完成: 共 {len(self._cases)} 个用例")
        return self._cases

    def _case_file_for(self, xml_path: Path) -> str:
        """计算 xml_path 相对模块 case/ 目录的 POSIX 路径（case_file）。

        单元测试等场景下常直接用任意临时文件构造 CaseParser（不在真实的
        ``{module}/case/`` 结构下），此时无法算出相对路径，退化为文件名本身。
        """
        try:
            return relative_case_file(self._module_dir, xml_path)
        except ValueError:
            return xml_path.name

    def _parse_file(self, xml_path: Path) -> List[Dict[str, Any]]:
        """解析单个 case XML 文件"""
        logger.debug(f"解析用例文件: {xml_path}")
        RodskiXmlValidator.validate_file(xml_path, RodskiXmlValidator.KIND_CASE)
        tree = ET.parse(xml_path)
        root = tree.getroot()
        cases = []
        case_file = self._case_file_for(xml_path)

        # 读取根节点的 step_wait 属性（毫秒）
        step_wait_ms = root.get('step_wait', None)

        # 读取 <cases> 套件级 tags（逗号分隔 → list），所有 case 共享
        raw_suite_tags = (root.get('tags') or '').strip()
        suite_tags = [t.strip() for t in raw_suite_tags.split(',') if t.strip()] if raw_suite_tags else []

        # 同一用例文件内 case@id 必须唯一——execute="否" 的用例也参与检查
        # （v11.5.0 起，用例 ID 只要求文件内唯一；跨文件同 ID 合法）。
        seen_ids: set = set()
        for case_node in root.findall('case'):
            case_id = case_node.get('id', '')
            if case_id:
                if case_id in seen_ids:
                    raise DuplicateCaseIdInFileError(case_file=case_file, case_id=case_id)
                seen_ids.add(case_id)

            roam = case_node.get('roam', '否').strip()
            component_type = case_node.get('component_type', '').strip()
            if roam == '是' and component_type not in ('', '界面'):
                raise RoamUnsupportedCaseError(
                    case_id=case_id,
                    component_type=component_type,
                )

            # v11.13.0：test_case 可以没有步骤，但必须"有步骤或有描述"（校验先于副作用；
            # 与 XSD 一样对 execute="否" 的用例也生效）
            description_doc = self._parse_description(case_node.find('description'))
            test_case_node = case_node.find('test_case')
            if description_doc is None and (test_case_node is None or len(list(test_case_node)) == 0):
                raise CaseParseError(
                    f"用例 {case_id} 的 test_case 没有步骤，也没有 <description>：二者至少要有一个",
                    case_file=case_file,
                    case_id=case_id,
                )

            execute = case_node.get('execute', '否').strip()
            if execute != '是':
                continue

            test_case_steps = self._parse_phase_steps(case_node.find('test_case'))
            pre_process_steps = self._parse_phase_steps(case_node.find('pre_process'))
            post_process_steps = self._parse_phase_steps(case_node.find('post_process'))
            # 收集 test_case 阶段中的 scenario
            scenarios = [
                step for step in test_case_steps
                if isinstance(step, dict) and step.get('type') == 'scenario'
            ]

            case = {
                'case_id': case_id,
                'case_file': case_file,
                'case_uid': f"{case_file}::{case_id}",
                'title': case_node.get('title', ''),
                'description': case_node.get('description', ''),
                'component_type': component_type,
                'roam': roam,
                'expect_fail': case_node.get('expect_fail', '否').strip(),
                # 用例 tags = 文件级 <cases tags> + 用例级 <case tags>（case.xsd CaseType@tags），去重保序
                'tags': list(dict.fromkeys(suite_tags + [
                    t.strip() for t in (case_node.get('tags') or '').split(',') if t.strip()
                ])),
                'priority': (case_node.get('priority') or '').strip(),
                'step_wait': step_wait_ms,
                'metadata': self._parse_metadata(case_node.find('metadata')),
                # v11.13.0：<description format="markdown"> 元素（None 表示没有）
                'description_doc': description_doc,
                'pre_process': pre_process_steps,
                'test_case': test_case_steps,
                'post_process': post_process_steps,
                'scenarios': scenarios,
                'has_scenarios': len(scenarios) > 0,
            }
            cases.append(case)

        return cases

    def collect_scenario_metadata(self) -> List[Dict[str, Any]]:
        """收集 scenario 元数据索引。

        返回一行一个 scenario 的元数据，用于 selector 编译/筛选：
        - file_tags 来自 <cases tags="...">，当前存储在 case['tags']
        - scenario_tags 来自 <scenario tag="...">
        - effective_tags 为文件级 tags + scenario tags，按出现顺序去重
        """
        cases = self._cases or self.parse_cases()
        return self.collect_scenario_metadata_from_cases(cases)

    @staticmethod
    def collect_scenario_metadata_from_cases(cases: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """从已解析 case 列表生成 selector 元数据索引。

        含 scenario 的用例每个 scenario 一条（scenario_id 非空）；不含 scenario 的用例
        生成一条用例级记录（scenario_id 为空串），否则 selector 模式下这些用例无法被选中。
        """
        metadata: List[Dict[str, Any]] = []
        for case in cases:
            file_tags = list(case.get('tags') or [])
            if not case.get('scenarios'):
                metadata.append({
                    'case_id': case.get('case_id', ''),
                    'case_file': case.get('case_file', ''),
                    'case_priority': case.get('priority', ''),
                    'file_tags': file_tags,
                    'scenario_id': '',
                    'scenario_group': '',
                    'scenario_tags': [],
                    'effective_tags': list(dict.fromkeys(file_tags)),
                })
                continue
            for scenario in case.get('scenarios') or []:
                scenario_tags = list(scenario.get('tag') or [])
                effective_tags = list(dict.fromkeys(file_tags + scenario_tags))
                metadata.append({
                    'case_id': case.get('case_id', ''),
                    # v11.5.0 起用例身份 = case_file::case_id，selector 选择项需带上 case_file
                    'case_file': case.get('case_file', ''),
                    'case_priority': case.get('priority', ''),
                    'file_tags': file_tags,
                    'scenario_id': scenario.get('id', ''),
                    'scenario_group': scenario.get('group', ''),
                    'scenario_tags': scenario_tags,
                    'effective_tags': effective_tags,
                })
        return metadata

    @staticmethod
    def _parse_metadata(metadata_node: Optional[ET.Element]) -> Dict[str, str]:
        """解析元数据节点"""
        if metadata_node is None:
            return {}
        return {
            'created_by': metadata_node.get('created_by', ''),
            'created_at': metadata_node.get('created_at', ''),
            'updated_by': metadata_node.get('updated_by', ''),
            'updated_at': metadata_node.get('updated_at', ''),
            'success_rate': metadata_node.get('success_rate', ''),
            'last_run': metadata_node.get('last_run', ''),
        }

    @staticmethod
    def _parse_phase_steps(phase_node: Optional[ET.Element]) -> List[Dict[str, Any]]:
        """解析一个阶段容器内的全部 test_step，支持 if/elif/else、loop 和 scenario"""
        if phase_node is None:
            return []
        steps = []
        children = list(phase_node)
        i = 0
        while i < len(children):
            el = children[i]
            if el.tag == 'test_step':
                step = CaseParser._parse_step_element(el)
                if step.get('action'):
                    steps.append(step)
                i += 1
            elif el.tag == 'business_call':
                steps.append(CaseParser._parse_business_call_element(el))
                i += 1
            elif el.tag == 'gui_step':
                steps.append(CaseParser._parse_gui_step_element(el))
                i += 1
            elif el.tag == 'if':
                if_block = CaseParser._parse_if_element(el, depth=1)
                # 收集紧跟的 elif / else 元素
                elif_chain: List[Dict[str, Any]] = []
                else_steps: List[Dict[str, str]] = []
                j = i + 1
                while j < len(children):
                    nxt = children[j]
                    if nxt.tag == 'elif':
                        elif_chain.append({
                            'condition': str(nxt.get('condition', '') or '').strip(),
                            'steps': CaseParser._parse_branch_steps(nxt),
                        })
                        j += 1
                    elif nxt.tag == 'else':
                        else_steps = CaseParser._parse_branch_steps(nxt)
                        j += 1
                        break  # else 终止链
                    else:
                        break
                if elif_chain:
                    if_block['elif_chain'] = elif_chain
                if else_steps:
                    if_block['else_steps'] = else_steps
                steps.append(if_block)
                i = j
            elif el.tag == 'loop':
                steps.append(CaseParser._parse_loop_element(el))
                i += 1
            elif el.tag == 'scenario':
                steps.append(CaseParser._parse_scenario_element(el))
                i += 1
            else:
                # 跳过未识别的元素（如独立的 elif/else 不紧跟 if）
                i += 1
        return steps

    @staticmethod
    def _parse_step_element(el: ET.Element) -> Dict[str, str]:
        """解析 test_step 元素属性

        v11.0.0: 新增 match_mode 属性支持
        v11.12.0: 新增 timeout 属性（秒，仅 run 外部脚本）
        """
        step = {
            'action': str(el.get('action', '') or '').strip(),
            'model': str(el.get('model', '') or '').strip(),
            'data': str(el.get('data', '') or '').strip(),
            'match_mode': str(el.get('match_mode', 'strict') or 'strict').strip(),  # v11.0.0
        }
        timeout = str(el.get('timeout', '') or '').strip()
        if timeout:
            if step['action'].lower() != 'run':
                raise ValueError(
                    f"timeout 属性只能用于 run 步骤，当前 action={step['action']} "
                    f"(data={step['data']})"
                )
            step['timeout'] = timeout
        return step

    @staticmethod
    def _parse_business_call_element(el: ET.Element) -> Dict[str, str]:
        """解析 business_call 集成步骤属性。"""
        return {
            'type': 'business_call',
            'id': str(el.get('id', '') or '').strip(),
            'ref': str(el.get('ref', '') or '').strip(),
            'flow': str(el.get('flow', '') or '').strip(),
            'input': str(el.get('input', '') or '').strip(),
            'expect': str(el.get('expect', '') or '').strip(),
        }

    @staticmethod
    def _parse_gui_step_element(el: ET.Element) -> Dict[str, Any]:
        """解析 gui_step 步骤元素（v11.13.0）：正文为交给 gui-agent 的自然语言任务。"""
        step: Dict[str, Any] = {
            'type': 'gui_step',
            'title': str(el.get('title', '') or '').strip(),
            'text': (el.text or '').strip(),
        }
        timeout = str(el.get('timeout', '') or '').strip()
        if timeout:
            step['timeout'] = timeout
        return step

    @staticmethod
    def _parse_description(node: Optional[ET.Element]) -> Optional[Dict[str, str]]:
        """解析 case/description 元素（v11.13.0）；正文为空视为没有描述。"""
        if node is None:
            return None
        text = (node.text or '').strip()
        if not text:
            return None
        return {'format': str(node.get('format', 'markdown') or 'markdown').strip(), 'text': text}

    @staticmethod
    def _parse_if_element(el: ET.Element, depth: int = 1) -> Dict[str, Any]:
        """解析 if 条件元素（支持 else 分支和嵌套 if，最多 2 层）

        Args:
            el: if XML 元素
            depth: 当前嵌套深度（1 = 顶层，2 = 第二层）
        """
        condition = str(el.get('condition', '') or '').strip()

        # 解析 then 分支（直属子元素，支持 business_call 和嵌套 if）
        then_steps: List[Dict[str, Any]] = []
        for child in el:
            if child.tag == 'test_step' and child.get('action'):
                then_steps.append(CaseParser._parse_step_element(child))
            elif child.tag == 'business_call':
                then_steps.append(CaseParser._parse_business_call_element(child))
            elif child.tag == 'gui_step':
                then_steps.append(CaseParser._parse_gui_step_element(child))
            elif child.tag == 'if':
                if depth >= 2:
                    raise ValueError(
                        f"if 嵌套深度超过 2 层限制 (condition={condition})"
                    )
                then_steps.append(CaseParser._parse_if_element(child, depth=depth + 1))
            # else 元素在下面单独处理

        # 解析 else 分支（仅内联 else，非 phase 级别）
        else_steps: List[Dict[str, Any]] = []
        else_el = el.find('else')
        if else_el is not None:
            else_steps = CaseParser._parse_branch_steps(else_el)

        return {
            'type': 'if',
            'condition': condition,
            'steps': then_steps,
            'else_steps': else_steps,
        }

    @staticmethod
    def _parse_branch_steps(parent: ET.Element) -> List[Dict[str, Any]]:
        """解析 if/elif/else/loop 的直属动作，避免 business_call 被静默丢弃。"""
        steps: List[Dict[str, Any]] = []
        for child in parent:
            if child.tag == 'test_step' and child.get('action'):
                steps.append(CaseParser._parse_step_element(child))
            elif child.tag == 'business_call':
                steps.append(CaseParser._parse_business_call_element(child))
            elif child.tag == 'gui_step':
                steps.append(CaseParser._parse_gui_step_element(child))
        return steps

    @staticmethod
    def _parse_loop_element(el: ET.Element) -> Dict[str, Any]:
        """解析 loop 循环元素"""
        return {
            'type': 'loop',
            'range': str(el.get('range', '') or '').strip(),
            'var': str(el.get('var', 'item') or '').strip(),
            # 循环体与阶段容器同样支持 if/elif/else 链（case.xsd LoopContainerType），
            # 不能用 _parse_branch_steps，否则 if 块被静默丢弃
            'steps': CaseParser._parse_phase_steps(el),
        }

    @staticmethod
    def _parse_scenario_element(el: ET.Element) -> Dict[str, Any]:
        """解析 scenario 场景元素

        scenario 内部步骤复用 _parse_phase_steps 递归解析，
        支持 test_step / if / loop / 嵌套 scenario。
        """
        raw_tag = (el.get('tag') or '').strip()
        raw_depends = (el.get('depends') or '').strip()
        return {
            'type': 'scenario',
            'id': str(el.get('id', '') or '').strip(),
            'title': str(el.get('title', '') or '').strip(),
            'group': str(el.get('group', '') or '').strip(),
            'tag': [t.strip() for t in raw_tag.split(',') if t.strip()] if raw_tag else [],
            'depends': [d.strip() for d in raw_depends.split(',') if d.strip()] if raw_depends else [],
            'steps': CaseParser._parse_phase_steps(el),
        }

    def close(self):
        pass
