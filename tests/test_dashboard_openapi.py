from __future__ import annotations

import json

from tools.export_dashboard_openapi import export_openapi


def test_openapi_export_is_deterministic_and_get_only(tmp_path):
    first = export_openapi(tmp_path / "first.json")
    second = export_openapi(tmp_path / "second.json")
    assert first.read_bytes() == second.read_bytes()
    document = json.loads(first.read_text(encoding="utf-8"))
    methods = {
        method.upper()
        for path in document["paths"].values()
        for method in path
        if method in {"get", "post", "put", "patch", "delete"}
    }
    assert methods == {"GET"}
    assert "/api/v1/reports/latest" in document["paths"]
    assert "/api/v1/reviews/{review_id}" in document["paths"]
