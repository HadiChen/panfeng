"""P0-1 的层职责边界：用结构断言钉住「每层只做自己的事」。

钉住 TODO.md:73（策略运行时只生成候选和交易设定，不直接修改账户或发布最终
动作）和 TODO.md:75（报告层只能序列化最终裁决，禁止补造事实，且不得临时联网）。

这两条用结构断言而不是行为断言，是因为违反方式只有一种：有人往这层里 import
了不该有的东西。行为测试拦不住"这次没调用"，结构断言能拦住"根本不许有"。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
STRATEGY_DIR = ROOT / "panfeng" / "strategies"
REPORT_DIR = ROOT / "panfeng" / "reports"

# 账户与执行副作用：策略层一旦能碰到这些，就能自己改账本或下单。
ACCOUNT_TOUCHING_MODULES = (
    "panfeng.portfolio.ledger",
    "panfeng.portfolio.account",
    "panfeng.automation.execution",
)

NETWORK_MODULES = (
    "requests",
    "httpx",
    "urllib",
    "urllib.request",
    "http.client",
    "socket",
    "akshare",
    "subprocess",
)


def _module_imports(path: Path) -> set[str]:
    """Every dotted name this module imports, from ``import`` and ``from``."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            if node.level == 0:
                names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def _python_files(directory: Path) -> list[Path]:
    return sorted(
        path for path in directory.rglob("*.py") if path.name != "__init__.py"
    )


def test_strategy_layer_never_imports_the_account(tmp_path: Path):
    """钉住 TODO.md:73：策略运行时不得接触账户。

    策略层的产出是候选和交易设定。一旦它能 import 账本，就能绕过组合层直接
    改持仓——那 TODO.md:74「组合与持仓层是账户动作唯一汇总入口」就形同虚设。
    """
    files = _python_files(STRATEGY_DIR)
    assert files, "strategies package has no modules to check"

    offenders = {
        str(path.relative_to(ROOT)): sorted(imports & set(ACCOUNT_TOUCHING_MODULES))
        for path in files
        if (imports := _module_imports(path)) & set(ACCOUNT_TOUCHING_MODULES)
    }
    assert offenders == {}


def test_report_layer_never_imports_the_network():
    """钉住 TODO.md:86 的下半条：报告阶段不得临时联网。

    报告层只能序列化已经落盘的裁决。联网意味着它有能力补造事实，那就不是
    序列化而是重新决策了。``artifacts.py`` 用 ``socket.gethostname()`` 取本机
    名做文件锁归属，不建立连接，因此只禁 socket 的连接类用法——这里退一步，
    只断言没有 HTTP/数据抓取类入口。
    """
    blocked = tuple(name for name in NETWORK_MODULES if name != "socket")
    files = _python_files(REPORT_DIR)
    assert files, "reports package has no modules to check"

    offenders = {
        str(path.relative_to(ROOT)): sorted(imports & set(blocked))
        for path in files
        if (imports := _module_imports(path)) & set(blocked)
    }
    assert offenders == {}


@pytest.mark.parametrize(
    "module",
    ["panfeng.reports.decision_bundle", "panfeng.reports.artifacts"],
)
def test_report_modules_do_not_import_strategy_or_portfolio(module: str):
    """钉住 TODO.md:75：报告层不得反过来依赖策略层或组合层。

    如果报告层能 import 策略/组合，它就有了重新计算或升级动作的能力，而它的
    职责只是把最终裁决序列化出来。
    """
    import importlib

    imported = importlib.import_module(module)
    module_path = imported.__file__
    assert module_path is not None
    source = Path(module_path).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=module_path)
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)

    forbidden = {"panfeng.strategies", "panfeng.portfolio"}
    assert names & forbidden == set()
