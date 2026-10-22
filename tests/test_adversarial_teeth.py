"""Proof that the suite has teeth: break the code, watch the tests go red.

The last unchecked gate in TODO 第一节 reads:

    全部交易语义对抗测试通过，且真实工件证明测试不是只复述当前实现。

The second half is the part that is easy to fake.  A test suite that only
restates the implementation passes whatever the implementation does, so
"全部通过" carries no information.  The way to prove otherwise is to break the
implementation on purpose and require the suite to fail — and to require the
*same* file to pass untouched beforehand, so a red run means the sabotage was
caught rather than the file being broken all along.

Each case runs twice against one test file:

- **control** — no sabotage.  Must pass.  If it does not, the file is broken
  and the case proves nothing, so it fails loudly here.
- **sabotage** — the implementation is patched at every binding a consumer
  actually uses.  Must fail with ``ExitCode.TESTS_FAILED``: assertions must
  *fail*, not the collection *crash*.  A sabotage that breaks imports proves
  the file cannot run, not that its tests would notice.

Everything is in one process on purpose.  ``pytest.main`` with a plugin-free
call re-uses the modules already imported here, so the patch is visible to the
inner run — the same trick a conftest-level fixture would use, without
inventing a second mechanism to keep in sync.
"""

from __future__ import annotations

import pytest
from typing import Any

from tests._adversarial_teeth import SABOTAGES, Sabotage

_EXIT_OK = 0
_EXIT_TESTS_FAILED = 1


def _run(file: str) -> int:
    # The inner run reuses already-imported modules (see module docstring), so it
    # must NOT start a fresh process — but it still needs a sandbox-safe tmp root.
    # Without an explicit --basetemp the default tmp_path is blocked in some
    # sandboxes, which made every control run fail and the whole meta-test red
    # for environmental reasons rather than for missing teeth.  A per-case temp
    # dir keeps the inner run hermetic and reproducible both in CI and locally.
    import tempfile

    base = tempfile.mkdtemp(prefix="adversarial-")
    return int(
        pytest.main(
            ["-q", "--no-header", "-p", "no:cacheprovider", "--basetemp", base, file]
        )
    )


@pytest.mark.parametrize("case", SABOTAGES, ids=[item.name for item in SABOTAGES])
def test_the_suite_catches_the_sabotage(case: Sabotage, monkeypatch: Any) -> None:
    """Control green, sabotage red — the only shape that proves teeth."""
    control = _run(case.target_file)
    assert control == _EXIT_OK, (
        f"{case.target_file} does not pass unmodified, so this case cannot "
        "prove anything about the sabotage"
    )

    case.apply(monkeypatch)
    sabotaged = _run(case.target_file)
    assert sabotaged == _EXIT_TESTS_FAILED, (
        f"{case.name}: the suite stayed green under the sabotage — "
        f"{case.target_file} is restating the implementation"
    )


def test_every_sabotage_names_a_real_bug_and_a_real_file() -> None:
    """A table entry without a history or a witness is decoration."""
    for case in SABOTAGES:
        assert case.bug_class.strip(), case.name
        assert case.target_file.startswith("tests/test_"), case.name
