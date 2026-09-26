"""Freeze the sabotage run as an artifact: which test file caught which bug."""

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# generate.py sits six levels below the project root
_ROOT = Path(__file__).resolve().parents[6]
sys.path.insert(0, str(_ROOT))

import pytest  # noqa: E402  (sys.path must include the project root first)

from tests._adversarial_teeth import SABOTAGES  # noqa: E402

EXIT_TESTS_FAILED = 1
EXIT_OK = 0


def run(file: str) -> int:
    return int(pytest.main(["-q", "--no-header", "-p", "no:cacheprovider", file]))


class _NullMonkey:
    """A minimal stand-in for pytest's monkeypatch fixture."""

    def __init__(self) -> None:
        self._undo: list = []

    def setattr(self, target: object, name: str, value: object) -> None:
        original = getattr(target, name)
        self._undo.append(lambda: setattr(target, name, original))
        setattr(target, name, value)

    def undo(self) -> None:
        for restore in reversed(self._undo):
            restore()
        self._undo.clear()


results = []
for case in SABOTAGES:
    control = run(case.target_file)
    monkey = _NullMonkey()
    case.apply(monkey)
    try:
        sabotaged = run(case.target_file)
    finally:
        monkey.undo()
    results.append(
        {
            "sabotage": case.name,
            "bug_class": case.bug_class,
            "target_file": case.target_file,
            "control_exit": control,
            "sabotage_exit": sabotaged,
            "caught": sabotaged == EXIT_TESTS_FAILED,
            "control_green": control == EXIT_OK,
        }
    )

payload = {
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "method": (
        "each case runs its target test file twice in one process: control "
        "(no sabotage, must pass) then sabotage (implementation patched at "
        "every binding a consumer uses, must fail with ExitCode.TESTS_FAILED)"
    ),
    "results": results,
    "all_proven": all(r["caught"] and r["control_green"] for r in results),
}

out = Path(__file__).resolve().parent / "sabotage-results.json"
out.write_text(
    json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
digest = hashlib.sha256(out.read_bytes()).hexdigest()
Path(__file__).resolve().parent.joinpath("sabotage-results.sha256").write_text(
    f"{digest}  sabotage-results.json\n", encoding="utf-8"
)
print("all_proven:", payload["all_proven"])
for r in results:
    print(
        f"  {r['sabotage']:<32} control={r['control_exit']} sabotage={r['sabotage_exit']} caught={r['caught']}"
    )
print("sha256:", digest)
