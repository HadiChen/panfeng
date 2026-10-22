"""P0-2 TODO ``所有 v2 生产模块只从一个契约入口导入 DTO 和枚举``。

钉住两件事，缺一不可：

1. **唯一定义**：规范类型（``panfeng.contracts.__all__`` 里的类）在生产代码里
   只能有一个 ``class`` 定义。批次 1 的验收口径就是「rg 证明生产代码只剩一个
   定义」，这里把它变成可执行的断言而不是一次性的人工检查。

2. **唯一入口**：生产模块要用到规范类型时，只能从 ``panfeng.contracts`` 导入。
   领域模块可以有自己的领域结果类型，但**不得与规范类型同名**，否则同名的两个
   类会在导入处静默互相覆盖 —— ``signal_input.py`` 当初被迫写成
   ``SourceGate as CanonicalSourceGate`` 就是这条裂缝的现场证据。

不钉住会怎样：`DecisionStatus` 曾经在 ``dashboard/schemas.py`` 被重新定义过一份，
`SourceGate` 曾经有三份（契约 / 采集侧判定 / 展示投影）。值相同的时候没人发现，
等哪天某一侧改了枚举成员，报告层与展示层会对同一个状态给出不同答案，而测试全绿。

结构断言最容易"永远绿"，所以这两个断言都在提交前用注入变异验证过辨别力。
"""

from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

import pytest

import panfeng.contracts as canonical_contracts

_PRODUCTION_ROOT = Path(__file__).resolve().parents[1] / "panfeng"
_CONTRACTS_MODULE = "panfeng.contracts"


def _canonical_type_names() -> frozenset[str]:
    """规范类型 = ``contracts.__all__`` 里那些确实是类的导出项。

    用 ``isinstance(..., type)`` 过滤，把 ``UTC``（tzinfo 实例）、
    ``CANONICAL_OBJECT_TYPES``（dict）和两个函数排除掉。

    再用 ``__name__ == name`` 过滤掉弃用别名：批次 1 文档明文规定
    ``ActionDirective`` 只能作为 ``ActionPlan`` 的别名、不得形成第二个类，
    它是类型本身而不是第二个定义，不该参与"唯一定义"断言。
    """
    names = set()
    for name in canonical_contracts.__all__:
        value = getattr(canonical_contracts, name, None)
        if isinstance(value, type) and value.__name__ == name:
            names.add(name)
    return frozenset(names)


CANONICAL_TYPE_NAMES = _canonical_type_names()


def _production_modules() -> list[Path]:
    return sorted(_PRODUCTION_ROOT.rglob("*.py"))


def _toplevel_class_definitions() -> dict[str, list[str]]:
    found: dict[str, list[str]] = defaultdict(list)
    for path in _production_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in CANONICAL_TYPE_NAMES:
                relative = path.relative_to(_PRODUCTION_ROOT.parent)
                found[node.name].append(str(relative))
    return found


def test_canonical_types_are_actually_collected():
    """自检：规范类型集合不能是空的，否则下面两条断言会变成"永远绿"。

    这是结构测试最常见的失效方式 —— 扫描范围写错导致一条都不匹配，
    于是断言通过但什么也没钉住。
    """
    assert len(CANONICAL_TYPE_NAMES) >= 10
    for expected in ("ActionPlan", "DecisionStatus", "SourceGate", "StructureStage"):
        assert expected in CANONICAL_TYPE_NAMES


def test_each_canonical_type_has_exactly_one_definition():
    """规范 DTO 与枚举在生产代码里只能有一处 ``class`` 定义。"""
    definitions = _toplevel_class_definitions()

    duplicated = {
        name: sorted(paths) for name, paths in definitions.items() if len(paths) > 1
    }
    assert duplicated == {}, f"规范类型被重复定义：{duplicated}"

    # contracts.py 必须是它们的定义处，不能整个类型只活在别处。
    missing = sorted(CANONICAL_TYPE_NAMES - set(definitions))
    assert missing == [], f"规范类型在 contracts.py 里没有定义：{missing}"


@pytest.mark.parametrize("name", sorted(CANONICAL_TYPE_NAMES))
def test_canonical_type_is_defined_in_contracts_module(name: str):
    """逐个钉住：每个规范类型的唯一定义都落在 ``panfeng/contracts.py``。"""
    definitions = _toplevel_class_definitions()
    assert definitions[name] == ["panfeng/contracts.py"]


def test_production_modules_import_canonical_types_only_from_contracts():
    """生产模块使用规范类型时，只从 ``panfeng.contracts`` 这一个入口导入。

    从别的模块导入同名类型是裂缝：两份定义一旦漂移，导入处拿到的到底是哪一个
    取决于 import 语句的先后顺序。
    """
    violations: list[str] = []

    for path in _production_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = node.module or ""
            if module == _CONTRACTS_MODULE:
                continue
            for alias in node.names:
                if alias.name in CANONICAL_TYPE_NAMES:
                    relative = path.relative_to(_PRODUCTION_ROOT.parent)
                    violations.append(f"{relative}:{node.lineno} -> {alias.name}")

    assert violations == [], f"规范类型从非契约入口导入：{violations}"
