# Decision Bundle

## Overview

```json
{
  "input_manifest_hash": "sha256:9f202e6282751682b16c378a8da37eb071db51aa3c977da7fa1d0541dbd4b792",
  "lifecycle_scope": null,
  "offline": true,
  "preregistration_artifact": null,
  "report_id": "2026-09-10-close-20260910T120800000000Z",
  "research_only": true,
  "schema_version": 2,
  "status": "ready",
  "strategy_identity": null
}
```

## Data Integrity

```json
{
  "facts": {
    "items": [
      {
        "as_of": "2026-09-10T10:05:28.086116+00:00",
        "asset_type": "index",
        "checked_at": "2026-09-10T10:05:28.086116+00:00",
        "close": 3934.4,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "000001.SH:hithink:daily_history:2026-09-10:none",
        "high": 3949.25,
        "low": 3927.35,
        "open": 3939.09,
        "raw_content_hash": "sha256:e0574e921e88c33add44b9776bff1601ea925f93f3e8edb40e8f518a79564b20",
        "raw_metadata": {
          "content_hash": "sha256:e0574e921e88c33add44b9776bff1601ea925f93f3e8edb40e8f518a79564b20",
          "endpoint": "index.history",
          "request_key": "history:000001.SH:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:28.027843+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/a9b12acae1b0f502-20260910T100528027688Z-7ab2adc972e4430bb143199a7f126bfb.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-10T10:05:28.027843+00:00",
        "source": "hithink",
        "thscode": "000001.SH",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 779672690000.0,
        "volume": 48467511000
      },
      {
        "as_of": "2026-09-10T10:05:39.688515+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-10T10:05:39.688515+00:00",
        "close": 38.68,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "000426.SZ:hithink:daily_history:2026-09-10:forward",
        "high": 39.05,
        "low": 38.12,
        "open": 38.74,
        "raw_content_hash": "sha256:50de5517e0a751cc3ccc3fd3ab2df5d79ebe1a5bc849e82e79e8cc7225342ee6",
        "raw_metadata": {
          "content_hash": "sha256:50de5517e0a751cc3ccc3fd3ab2df5d79ebe1a5bc849e82e79e8cc7225342ee6",
          "endpoint": "market.history",
          "request_key": "history:000426.SZ:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:39.664490+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/ccf5539e14afb1c5-20260910T100539664305Z-74778af01d1a45d1a615d5d8208f5ea4.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-10T10:05:39.664490+00:00",
        "source": "hithink",
        "thscode": "000426.SZ",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 1465960092.86,
        "volume": 37898205
      },
      {
        "as_of": "2026-09-10T10:05:37.992834+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-10T10:05:37.992834+00:00",
        "close": 35.22,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "000603.SZ:hithink:daily_history:2026-09-10:forward",
        "high": 35.39,
        "low": 34.4,
        "open": 34.91,
        "raw_content_hash": "sha256:d67e127c89db4b4be73f6db512b96128e8341783d060438143a0cd1c80d03c3d",
        "raw_metadata": {
          "content_hash": "sha256:d67e127c89db4b4be73f6db512b96128e8341783d060438143a0cd1c80d03c3d",
          "endpoint": "market.history",
          "request_key": "history:000603.SZ:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:37.962070+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/523dffffa14fe2e8-20260910T100537961903Z-0101221e467143a9a0015c19b842c4de.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-10T10:05:37.962070+00:00",
        "source": "hithink",
        "thscode": "000603.SZ",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 954867989.29,
        "volume": 27296018
      },
      {
        "as_of": "2026-09-10T10:05:47.878559+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-10T10:05:47.878559+00:00",
        "close": 58.34,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002156.SZ:hithink:daily_history:2026-09-10:forward",
        "high": 59.23,
        "low": 57.51,
        "open": 57.65,
        "raw_content_hash": "sha256:e8b3ba589390604cbccbf75aa93ce0adaa0486cc686fb00bfa0e54a989cc67b8",
        "raw_metadata": {
          "content_hash": "sha256:e8b3ba589390604cbccbf75aa93ce0adaa0486cc686fb00bfa0e54a989cc67b8",
          "endpoint": "market.history",
          "request_key": "history:002156.SZ:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:47.853699+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/9cd28ca6a8a5803e-20260910T100547853516Z-b3ac10654db34f43bd4b5adf9bbf7bf7.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-10T10:05:47.853699+00:00",
        "source": "hithink",
        "thscode": "002156.SZ",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 2422551521.77,
        "volume": 41421512
      },
      {
        "as_of": "2026-09-10T10:05:42.983264+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-10T10:05:42.983264+00:00",
        "close": 16.38,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002185.SZ:hithink:daily_history:2026-09-10:forward",
        "high": 16.56,
        "low": 15.9,
        "open": 16.0,
        "raw_content_hash": "sha256:c2bef4b4637ad0e95411c9197fd115044eebcf1b04c8b837071e8b73854dbdc6",
        "raw_metadata": {
          "content_hash": "sha256:c2bef4b4637ad0e95411c9197fd115044eebcf1b04c8b837071e8b73854dbdc6",
          "endpoint": "market.history",
          "request_key": "history:002185.SZ:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:42.959850+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/192a34dfad755de1-20260910T100542959686Z-f710c52fba2642a5a07ab504aac785bd.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-10T10:05:42.959850+00:00",
        "source": "hithink",
        "thscode": "002185.SZ",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 3609109694.12,
        "volume": 219944450
      },
      {
        "as_of": "2026-09-10T10:05:49.462492+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-10T10:05:49.462492+00:00",
        "close": 61.08,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002837.SZ:hithink:daily_history:2026-09-10:forward",
        "high": 62.34,
        "low": 60.83,
        "open": 61.52,
        "raw_content_hash": "sha256:77b9707d544121b39b11cbf9c9ff8a3448d3a225baab54d3f7f5bd2cd147bd94",
        "raw_metadata": {
          "content_hash": "sha256:77b9707d544121b39b11cbf9c9ff8a3448d3a225baab54d3f7f5bd2cd147bd94",
          "endpoint": "market.history",
          "request_key": "history:002837.SZ:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:49.436981+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/324085ccc6a2f762-20260910T100549436822Z-e5d801321f694e41bc88a84af686730d.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-10T10:05:49.436981+00:00",
        "source": "hithink",
        "thscode": "002837.SZ",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 1811225190.91,
        "volume": 29502774
      },
      {
        "as_of": "2026-09-10T10:05:36.337912+00:00",
        "asset_type": "etf",
        "checked_at": "2026-09-10T10:05:36.337912+00:00",
        "close": 0.666,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "159516.SZ:hithink:daily_history:2026-09-10:none",
        "high": 0.675,
        "low": 0.657,
        "open": 0.661,
        "raw_content_hash": "sha256:73d10f9d3fc2d7ef1632975a2610296bbfdca131a3129423aaa4b7b7e37487b9",
        "raw_metadata": {
          "content_hash": "sha256:73d10f9d3fc2d7ef1632975a2610296bbfdca131a3129423aaa4b7b7e37487b9",
          "endpoint": "fund.history",
          "request_key": "history:159516.SZ:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:36.315549+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/fund.history/a44e72a4edd28326-20260910T100536315385Z-c58095d7ef6e4a28a91afc5848ff3332.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-10T10:05:36.315549+00:00",
        "source": "hithink",
        "thscode": "159516.SZ",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 1505313400.0,
        "volume": 2258701400
      },
      {
        "as_of": "2026-09-10T10:05:34.665608+00:00",
        "asset_type": "etf",
        "checked_at": "2026-09-10T10:05:34.665608+00:00",
        "close": 1.652,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "159652.SZ:hithink:daily_history:2026-09-10:none",
        "high": 1.669,
        "low": 1.644,
        "open": 1.664,
        "raw_content_hash": "sha256:d7b0864807eb24d67e680f30762eb7fe163e3b30628ea4fa09a004ea0173da12",
        "raw_metadata": {
          "content_hash": "sha256:d7b0864807eb24d67e680f30762eb7fe163e3b30628ea4fa09a004ea0173da12",
          "endpoint": "fund.history",
          "request_key": "history:159652.SZ:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:34.642355+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/fund.history/86ac9eca173c27b1-20260910T100534642207Z-112cbdf1dd58433fb2eb31aa6ce3825b.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-10T10:05:34.642355+00:00",
        "source": "hithink",
        "thscode": "159652.SZ",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 118530369.0,
        "volume": 71668300
      },
      {
        "as_of": "2026-09-10T10:05:44.549212+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-10T10:05:44.549212+00:00",
        "close": 146.96,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "600183.SH:hithink:daily_history:2026-09-10:forward",
        "high": 151.3,
        "low": 145.0,
        "open": 145.02,
        "raw_content_hash": "sha256:8c2cb55e8a24d844853823bbc69fb441e31d05cff0dc839898a2454efbccdc31",
        "raw_metadata": {
          "content_hash": "sha256:8c2cb55e8a24d844853823bbc69fb441e31d05cff0dc839898a2454efbccdc31",
          "endpoint": "market.history",
          "request_key": "history:600183.SH:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:44.525735+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/0832033bc779fda5-20260910T100544525587Z-f4bdff2182cb40a4b307dd6d55d308ce.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-10T10:05:44.525735+00:00",
        "source": "hithink",
        "thscode": "600183.SH",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 8625341225.14,
        "volume": 58353960
      },
      {
        "as_of": "2026-09-10T10:05:46.284540+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-10T10:05:46.284540+00:00",
        "close": 68.12,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "600584.SH:hithink:daily_history:2026-09-10:forward",
        "high": 69.44,
        "low": 67.12,
        "open": 68.0,
        "raw_content_hash": "sha256:1b9db29156371eddb2392c2e4e770846270d4932d1a8d0ce76d6434ab93d248e",
        "raw_metadata": {
          "content_hash": "sha256:1b9db29156371eddb2392c2e4e770846270d4932d1a8d0ce76d6434ab93d248e",
          "endpoint": "market.history",
          "request_key": "history:600584.SH:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:46.258583+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/84aa07f3b1acb3a4-20260910T100546258299Z-c7821d804cd249ceb20214d8b44fbfe9.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-10T10:05:46.258583+00:00",
        "source": "hithink",
        "thscode": "600584.SH",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 3301892358.79,
        "volume": 48193622
      },
      {
        "as_of": "2026-09-10T10:05:41.393995+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-10T10:05:41.393995+00:00",
        "close": 34.11,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "601899.SH:hithink:daily_history:2026-09-10:forward",
        "high": 34.39,
        "low": 33.97,
        "open": 34.08,
        "raw_content_hash": "sha256:b1cf02b4a445cbf1f102d2704abf251a9cb851a8f44015f66431d8c973163b7d",
        "raw_metadata": {
          "content_hash": "sha256:b1cf02b4a445cbf1f102d2704abf251a9cb851a8f44015f66431d8c973163b7d",
          "endpoint": "market.history",
          "request_key": "history:601899.SH:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:41.367126+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/03b558ff1a883f9f-20260910T100541366965Z-e3713c36a30c435f88006b7bf79a2762.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-10T10:05:41.367126+00:00",
        "source": "hithink",
        "thscode": "601899.SH",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 3407050573.87,
        "volume": 99820005
      },
      {
        "as_of": "2026-09-10T10:05:51.038550+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-10T10:05:51.038550+00:00",
        "close": 3825.69,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885530.TI:hithink:daily_history:2026-09-10:none",
        "high": 3866.451,
        "low": 3810.499,
        "open": 3862.143,
        "raw_content_hash": "sha256:97ea129ec5d693e4d68a62d24c018a48f02f347f9e99a627c9fe20450cbbfc3c",
        "raw_metadata": {
          "content_hash": "sha256:97ea129ec5d693e4d68a62d24c018a48f02f347f9e99a627c9fe20450cbbfc3c",
          "endpoint": "index.history",
          "request_key": "history:885530.TI:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:51.013640+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/80084da4ac8cc913-20260910T100551013484Z-b11dae2e08f0427da631fadc3d3e3366.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-10T10:05:51.013640+00:00",
        "source": "hithink",
        "thscode": "885530.TI",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 53606016000.0,
        "volume": 3613407100
      },
      {
        "as_of": "2026-09-10T10:05:52.659152+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-10T10:05:52.659152+00:00",
        "close": 3522.629,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885552.TI:hithink:daily_history:2026-09-10:none",
        "high": 3548.936,
        "low": 3517.268,
        "open": 3547.128,
        "raw_content_hash": "sha256:b7185865bf1237b0714a1146238cc3487b953d9d619a7a450286c65bc87f0685",
        "raw_metadata": {
          "content_hash": "sha256:b7185865bf1237b0714a1146238cc3487b953d9d619a7a450286c65bc87f0685",
          "endpoint": "index.history",
          "request_key": "history:885552.TI:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:52.636388+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/f6209faebffe7440-20260910T100552636227Z-2500167000eb4679a19a36af8f2dbef7.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-10T10:05:52.636388+00:00",
        "source": "hithink",
        "thscode": "885552.TI",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 88545881000.0,
        "volume": 5803142100
      },
      {
        "as_of": "2026-09-10T10:05:54.315540+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-10T10:05:54.315540+00:00",
        "close": 4810.499,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885756.TI:hithink:daily_history:2026-09-10:none",
        "high": 4860.283,
        "low": 4799.806,
        "open": 4833.577,
        "raw_content_hash": "sha256:5077d392ced5f7de3316c68777edb9d7a17d7553eb0970ee869d5d3e327eedc9",
        "raw_metadata": {
          "content_hash": "sha256:5077d392ced5f7de3316c68777edb9d7a17d7553eb0970ee869d5d3e327eedc9",
          "endpoint": "index.history",
          "request_key": "history:885756.TI:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:54.292963+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/d41957e2a7d54d36-20260910T100554292809Z-97c9207ab7b6428b9e7717a40d49c9c2.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-10T10:05:54.292963+00:00",
        "source": "hithink",
        "thscode": "885756.TI",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 568270590000.0,
        "volume": 15619128000
      },
      {
        "as_of": "2026-09-10T10:05:57.576886+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-10T10:05:57.576886+00:00",
        "close": 2208.34,
        "data_date": "2026-09-10",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "886044.TI:hithink:daily_history:2026-09-10:none",
        "high": 2234.145,
        "low": 2208.34,
        "open": 2233.184,
        "raw_content_hash": "sha256:5f8b4fec610d630fd0bd1575e8797fad40d8c3c357846ae89cb87b59086f9891",
        "raw_metadata": {
          "content_hash": "sha256:5f8b4fec610d630fd0bd1575e8797fad40d8c3c357846ae89cb87b59086f9891",
          "endpoint": "index.history",
          "request_key": "history:886044.TI:2025-08-06:2026-09-10",
          "requested_at": "2026-09-10T10:05:57.552764+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/054bbf770cdf1ac8-20260910T100557552620Z-fd18b87b161b419cb88ee7e24025bf7d.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-10T10:05:57.552764+00:00",
        "source": "hithink",
        "thscode": "886044.TI",
        "timestamp_ms": 1788969600000,
        "timezone": "Asia/Shanghai",
        "turnover": 177115590000.0,
        "volume": 5576093300
      }
    ],
    "manifest_digest": "sha256:9f202e6282751682b16c378a8da37eb071db51aa3c977da7fa1d0541dbd4b792",
    "run_id": "2026-09-10-close-20260910T120800000000Z",
    "time_context": {
      "as_of": "2026-09-10T15:05:00+08:00",
      "checked_at": "2026-09-10T20:08:00+08:00",
      "session": "close",
      "trade_date": "2026-09-10"
    },
    "trade_date": "2026-09-10",
    "universe_digest": "sha256:852f30d4fd331009e72b6a1b8966f29ee834c7c1aa515a301413ea9e89133adf"
  },
  "reason_codes": [],
  "source_gates": {
    "v2-point-in-time-source:2026-09-10:close": {
      "adjustment_mode": null,
      "data_date": "2026-09-10",
      "error_refs": [],
      "evidence_refs": [
        "source-history:000001.SH:hithink:2026-09-10T10:05:28.086116+00:00",
        "source-history:000426.SZ:hithink:2026-09-10T10:05:39.688515+00:00",
        "source-history:000603.SZ:hithink:2026-09-10T10:05:37.992834+00:00",
        "source-history:002156.SZ:hithink:2026-09-10T10:05:47.878559+00:00",
        "source-history:002185.SZ:hithink:2026-09-10T10:05:42.983264+00:00",
        "source-history:002837.SZ:hithink:2026-09-10T10:05:49.462492+00:00",
        "source-history:159516.SZ:hithink:2026-09-10T10:05:36.337912+00:00",
        "source-history:159652.SZ:hithink:2026-09-10T10:05:34.665608+00:00",
        "source-history:600183.SH:hithink:2026-09-10T10:05:44.549212+00:00",
        "source-history:600584.SH:hithink:2026-09-10T10:05:46.284540+00:00",
        "source-history:601899.SH:hithink:2026-09-10T10:05:41.393995+00:00",
        "source-history:885530.TI:hithink:2026-09-10T10:05:51.038550+00:00",
        "source-history:885552.TI:hithink:2026-09-10T10:05:52.659152+00:00",
        "source-history:885756.TI:hithink:2026-09-10T10:05:54.315540+00:00",
        "source-history:886044.TI:hithink:2026-09-10T10:05:57.576886+00:00",
        "universe-manifest:sha256:852f30d4fd331009e72b6a1b8966f29ee834c7c1aa515a301413ea9e89133adf",
        "fact:000001.SH:hithink:daily_history:2026-09-10:none",
        "raw:sha256:e0574e921e88c33add44b9776bff1601ea925f93f3e8edb40e8f518a79564b20",
        "fact:000426.SZ:hithink:daily_history:2026-09-10:forward",
        "raw:sha256:50de5517e0a751cc3ccc3fd3ab2df5d79ebe1a5bc849e82e79e8cc7225342ee6",
        "fact:000603.SZ:hithink:daily_history:2026-09-10:forward",
        "raw:sha256:d67e127c89db4b4be73f6db512b96128e8341783d060438143a0cd1c80d03c3d",
        "fact:002156.SZ:hithink:daily_history:2026-09-10:forward",
        "raw:sha256:e8b3ba589390604cbccbf75aa93ce0adaa0486cc686fb00bfa0e54a989cc67b8",
        "fact:002185.SZ:hithink:daily_history:2026-09-10:forward",
        "raw:sha256:c2bef4b4637ad0e95411c9197fd115044eebcf1b04c8b837071e8b73854dbdc6",
        "fact:002837.SZ:hithink:daily_history:2026-09-10:forward",
        "raw:sha256:77b9707d544121b39b11cbf9c9ff8a3448d3a225baab54d3f7f5bd2cd147bd94",
        "fact:159516.SZ:hithink:daily_history:2026-09-10:none",
        "raw:sha256:73d10f9d3fc2d7ef1632975a2610296bbfdca131a3129423aaa4b7b7e37487b9",
        "fact:159652.SZ:hithink:daily_history:2026-09-10:none",
        "raw:sha256:d7b0864807eb24d67e680f30762eb7fe163e3b30628ea4fa09a004ea0173da12",
        "fact:600183.SH:hithink:daily_history:2026-09-10:forward",
        "raw:sha256:8c2cb55e8a24d844853823bbc69fb441e31d05cff0dc839898a2454efbccdc31",
        "fact:600584.SH:hithink:daily_history:2026-09-10:forward",
        "raw:sha256:1b9db29156371eddb2392c2e4e770846270d4932d1a8d0ce76d6434ab93d248e",
        "fact:601899.SH:hithink:daily_history:2026-09-10:forward",
        "raw:sha256:b1cf02b4a445cbf1f102d2704abf251a9cb851a8f44015f66431d8c973163b7d",
        "fact:885530.TI:hithink:daily_history:2026-09-10:none",
        "raw:sha256:97ea129ec5d693e4d68a62d24c018a48f02f347f9e99a627c9fe20450cbbfc3c",
        "fact:885552.TI:hithink:daily_history:2026-09-10:none",
        "raw:sha256:b7185865bf1237b0714a1146238cc3487b953d9d619a7a450286c65bc87f0685",
        "fact:885756.TI:hithink:daily_history:2026-09-10:none",
        "raw:sha256:5077d392ced5f7de3316c68777edb9d7a17d7553eb0970ee869d5d3e327eedc9",
        "fact:886044.TI:hithink:daily_history:2026-09-10:none",
        "raw:sha256:5f8b4fec610d630fd0bd1575e8797fad40d8c3c357846ae89cb87b59086f9891",
        "fact-input-manifest:sha256:9f202e6282751682b16c378a8da37eb071db51aa3c977da7fa1d0541dbd4b792"
      ],
      "gate_id": "v2-point-in-time-source:2026-09-10:close",
      "last_success_at": "2026-09-10T10:05:57.576886+00:00",
      "reason": "point-in-time source observations and facts are available",
      "reason_codes": [],
      "source_identity": [
        "hithink:hithink-finance:forward",
        "hithink:hithink-finance:none"
      ],
      "status": "available"
    }
  },
  "status": "ready"
}
```

## Market State

```json
{
  "status": "unknown",
  "trade_date": "2026-09-10"
}
```

## Sector State

```json
{
  "status": "unknown",
  "trade_date": "2026-09-10"
}
```

## Strategy Candidates

```json
[
  {
    "candidate_id": "000603.SZ:2026-09-10:watch_or_reject",
    "classification": "watch_only",
    "code": "000603.SZ",
    "evidence_refs": [
      "fact:000603.SZ:2026-09-10"
    ],
    "invalidation_price": 31.29,
    "name": "000603.SZ",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:000603.SZ:2026-09-10"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 31.29,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 35.6065,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 35.6065
  },
  {
    "candidate_id": "000426.SZ:2026-09-10:watch_or_reject",
    "classification": "watch_only",
    "code": "000426.SZ",
    "evidence_refs": [
      "fact:000426.SZ:2026-09-10"
    ],
    "invalidation_price": 35.85,
    "name": "000426.SZ",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:000426.SZ:2026-09-10"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 35.85,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 39.112,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 39.112
  },
  {
    "candidate_id": "601899.SH:2026-09-10:breakout_follow",
    "classification": "watch_only",
    "code": "601899.SH",
    "evidence_refs": [
      "fact:601899.SH:2026-09-10"
    ],
    "invalidation_price": 32.11,
    "name": "601899.SH",
    "reason_codes": [
      "missing_required:intraday_vwap,sector_sync",
      "condition_failed:breakout_holds",
      "condition_failed:volume_confirms",
      "condition_unknown:reclaimed_vwap",
      "condition_failed:market_tailwind",
      "condition_unknown:sector_sync"
    ],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:601899.SH:2026-09-10"
          ],
          "name": "trend_extension_structure",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:601899.SH:2026-09-10"
          ],
          "name": "breakout_holds",
          "reason_code": "condition_failed:breakout_holds",
          "required": true,
          "state": "failed"
        },
        {
          "evidence_refs": [
            "fact:601899.SH:2026-09-10"
          ],
          "name": "volume_confirms",
          "reason_code": "condition_failed:volume_confirms",
          "required": true,
          "state": "failed"
        },
        {
          "evidence_refs": [
            "fact:601899.SH:2026-09-10"
          ],
          "name": "reclaimed_vwap",
          "reason_code": "condition_unknown:reclaimed_vwap",
          "required": true,
          "state": "unknown"
        },
        {
          "evidence_refs": [
            "fact:601899.SH:2026-09-10"
          ],
          "name": "market_tailwind",
          "reason_code": "condition_failed:market_tailwind",
          "required": true,
          "state": "failed"
        },
        {
          "evidence_refs": [
            "fact:601899.SH:2026-09-10"
          ],
          "name": "sector_sync",
          "reason_code": "condition_unknown:sector_sync",
          "required": true,
          "state": "unknown"
        },
        {
          "evidence_refs": [
            "fact:601899.SH:2026-09-10"
          ],
          "name": "not_overextended",
          "reason_code": null,
          "required": false,
          "state": "passed"
        }
      ],
      "invalidation_price": 32.11,
      "no_chase": false,
      "reason_codes": [
        "missing_required:intraday_vwap,sector_sync",
        "condition_failed:breakout_holds",
        "condition_failed:volume_confirms",
        "condition_unknown:reclaimed_vwap",
        "condition_failed:market_tailwind",
        "condition_unknown:sector_sync"
      ],
      "required": [
        "close",
        "prior_high_20",
        "volume_ratio_5",
        "intraday_vwap",
        "market_context_direction",
        "sector_sync",
        "invalidation_price"
      ],
      "setup_type": "breakout_follow",
      "status": "reject",
      "supporting": [
        "relative_strength",
        "probe_validation",
        "volume_price_state"
      ],
      "t1_required": true,
      "trigger_price": 33.718,
      "veto": [
        "failed_breakout",
        "sector_retreat",
        "risk_veto"
      ]
    },
    "setup_status": "reject",
    "setup_type": "breakout_follow",
    "structure_rule": "trend_extension",
    "structure_stage": "trend_extension",
    "structure_transition": "stage_candidate",
    "trigger_price": 33.718
  },
  {
    "candidate_id": "002185.SZ:2026-09-10:watch_or_reject",
    "classification": "watch_only",
    "code": "002185.SZ",
    "evidence_refs": [
      "fact:002185.SZ:2026-09-10"
    ],
    "invalidation_price": 15.57,
    "name": "002185.SZ",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:002185.SZ:2026-09-10"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 15.57,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 16.904999999999998,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 16.904999999999998
  },
  {
    "candidate_id": "600183.SH:2026-09-10:trend_reclaim_vwap",
    "classification": "watch_only",
    "code": "600183.SH",
    "evidence_refs": [
      "fact:600183.SH:2026-09-10"
    ],
    "invalidation_price": 125.47,
    "name": "600183.SH",
    "reason_codes": [
      "missing_required:intraday_vwap,new_low_15m,new_low_30m",
      "condition_unknown:reclaimed_vwap",
      "condition_unknown:intraday_not_making_new_low",
      "condition_failed:market_tailwind",
      "condition_unknown:sector_sync"
    ],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-10"
          ],
          "name": "trend_structure",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-10"
          ],
          "name": "ma5_and_ma20_turn_up",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-10"
          ],
          "name": "price_at_ma60",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-10"
          ],
          "name": "reclaimed_vwap",
          "reason_code": "condition_unknown:reclaimed_vwap",
          "required": true,
          "state": "unknown"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-10"
          ],
          "name": "intraday_not_making_new_low",
          "reason_code": "condition_unknown:intraday_not_making_new_low",
          "required": true,
          "state": "unknown"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-10"
          ],
          "name": "market_tailwind",
          "reason_code": "condition_failed:market_tailwind",
          "required": true,
          "state": "failed"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-10"
          ],
          "name": "sector_sync",
          "reason_code": "condition_unknown:sector_sync",
          "required": true,
          "state": "unknown"
        }
      ],
      "invalidation_price": 125.47,
      "no_chase": false,
      "reason_codes": [
        "missing_required:intraday_vwap,new_low_15m,new_low_30m",
        "condition_unknown:reclaimed_vwap",
        "condition_unknown:intraday_not_making_new_low",
        "condition_failed:market_tailwind",
        "condition_unknown:sector_sync"
      ],
      "required": [
        "close",
        "intraday_vwap",
        "market_context_direction",
        "ma5_slope_pct_5d",
        "ma20_slope_pct_5d",
        "ma60_slope_pct_5d",
        "new_low_15m",
        "new_low_30m",
        "invalidation_price"
      ],
      "setup_type": "trend_reclaim_vwap",
      "status": "reject",
      "supporting": [
        "volume_ratio_5",
        "anchored_vwap",
        "sector_sync"
      ],
      "t1_required": true,
      "trigger_price": 145.41000000000003,
      "veto": [
        "vwap_failure",
        "sector_retreat"
      ]
    },
    "setup_status": "reject",
    "setup_type": "trend_reclaim_vwap",
    "structure_rule": "trend_reclaim",
    "structure_stage": "trend_reclaim",
    "structure_transition": "stage_candidate",
    "trigger_price": 145.41000000000003
  },
  {
    "candidate_id": "600584.SH:2026-09-10:watch_or_reject",
    "classification": "watch_only",
    "code": "600584.SH",
    "evidence_refs": [
      "fact:600584.SH:2026-09-10"
    ],
    "invalidation_price": 67.36,
    "name": "600584.SH",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:600584.SH:2026-09-10"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 67.36,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 74.60249999999999,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 74.60249999999999
  },
  {
    "candidate_id": "002156.SZ:2026-09-10:watch_or_reject",
    "classification": "watch_only",
    "code": "002156.SZ",
    "evidence_refs": [
      "fact:002156.SZ:2026-09-10"
    ],
    "invalidation_price": 56.87,
    "name": "002156.SZ",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:002156.SZ:2026-09-10"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 56.87,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 62.028499999999994,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 62.028499999999994
  },
  {
    "candidate_id": "002837.SZ:2026-09-10:watch_or_reject",
    "classification": "watch_only",
    "code": "002837.SZ",
    "evidence_refs": [
      "fact:002837.SZ:2026-09-10"
    ],
    "invalidation_price": 52.59,
    "name": "002837.SZ",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:002837.SZ:2026-09-10"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 52.59,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 62.977999999999994,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 62.977999999999994
  }
]
```

## Position Actions

```json
[
  {
    "account_id": null,
    "action_plan_id": "2026-09-10-close-20260910T120800000000Z:no-action",
    "action_type": "no_action",
    "as_of": "2026-09-10T12:08:00+00:00",
    "candidate_id": null,
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": null,
    "data_date": "2026-09-10",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "source-history:000001.SH:hithink:2026-09-10T10:05:28.086116+00:00",
      "source-history:000426.SZ:hithink:2026-09-10T10:05:39.688515+00:00",
      "source-history:000603.SZ:hithink:2026-09-10T10:05:37.992834+00:00",
      "source-history:002156.SZ:hithink:2026-09-10T10:05:47.878559+00:00",
      "source-history:002185.SZ:hithink:2026-09-10T10:05:42.983264+00:00",
      "source-history:002837.SZ:hithink:2026-09-10T10:05:49.462492+00:00",
      "source-history:159516.SZ:hithink:2026-09-10T10:05:36.337912+00:00",
      "source-history:159652.SZ:hithink:2026-09-10T10:05:34.665608+00:00",
      "source-history:600183.SH:hithink:2026-09-10T10:05:44.549212+00:00",
      "source-history:600584.SH:hithink:2026-09-10T10:05:46.284540+00:00",
      "source-history:601899.SH:hithink:2026-09-10T10:05:41.393995+00:00",
      "source-history:885530.TI:hithink:2026-09-10T10:05:51.038550+00:00",
      "source-history:885552.TI:hithink:2026-09-10T10:05:52.659152+00:00",
      "source-history:885756.TI:hithink:2026-09-10T10:05:54.315540+00:00",
      "source-history:886044.TI:hithink:2026-09-10T10:05:57.576886+00:00",
      "universe-manifest:sha256:852f30d4fd331009e72b6a1b8966f29ee834c7c1aa515a301413ea9e89133adf",
      "fact:000001.SH:hithink:daily_history:2026-09-10:none",
      "raw:sha256:e0574e921e88c33add44b9776bff1601ea925f93f3e8edb40e8f518a79564b20",
      "fact:000426.SZ:hithink:daily_history:2026-09-10:forward",
      "raw:sha256:50de5517e0a751cc3ccc3fd3ab2df5d79ebe1a5bc849e82e79e8cc7225342ee6",
      "fact:000603.SZ:hithink:daily_history:2026-09-10:forward",
      "raw:sha256:d67e127c89db4b4be73f6db512b96128e8341783d060438143a0cd1c80d03c3d",
      "fact:002156.SZ:hithink:daily_history:2026-09-10:forward",
      "raw:sha256:e8b3ba589390604cbccbf75aa93ce0adaa0486cc686fb00bfa0e54a989cc67b8",
      "fact:002185.SZ:hithink:daily_history:2026-09-10:forward",
      "raw:sha256:c2bef4b4637ad0e95411c9197fd115044eebcf1b04c8b837071e8b73854dbdc6",
      "fact:002837.SZ:hithink:daily_history:2026-09-10:forward",
      "raw:sha256:77b9707d544121b39b11cbf9c9ff8a3448d3a225baab54d3f7f5bd2cd147bd94",
      "fact:159516.SZ:hithink:daily_history:2026-09-10:none",
      "raw:sha256:73d10f9d3fc2d7ef1632975a2610296bbfdca131a3129423aaa4b7b7e37487b9",
      "fact:159652.SZ:hithink:daily_history:2026-09-10:none",
      "raw:sha256:d7b0864807eb24d67e680f30762eb7fe163e3b30628ea4fa09a004ea0173da12",
      "fact:600183.SH:hithink:daily_history:2026-09-10:forward",
      "raw:sha256:8c2cb55e8a24d844853823bbc69fb441e31d05cff0dc839898a2454efbccdc31",
      "fact:600584.SH:hithink:daily_history:2026-09-10:forward",
      "raw:sha256:1b9db29156371eddb2392c2e4e770846270d4932d1a8d0ce76d6434ab93d248e",
      "fact:601899.SH:hithink:daily_history:2026-09-10:forward",
      "raw:sha256:b1cf02b4a445cbf1f102d2704abf251a9cb851a8f44015f66431d8c973163b7d",
      "fact:885530.TI:hithink:daily_history:2026-09-10:none",
      "raw:sha256:97ea129ec5d693e4d68a62d24c018a48f02f347f9e99a627c9fe20450cbbfc3c",
      "fact:885552.TI:hithink:daily_history:2026-09-10:none",
      "raw:sha256:b7185865bf1237b0714a1146238cc3487b953d9d619a7a450286c65bc87f0685",
      "fact:885756.TI:hithink:daily_history:2026-09-10:none",
      "raw:sha256:5077d392ced5f7de3316c68777edb9d7a17d7553eb0970ee869d5d3e327eedc9",
      "fact:886044.TI:hithink:daily_history:2026-09-10:none",
      "raw:sha256:5f8b4fec610d630fd0bd1575e8797fad40d8c3c357846ae89cb87b59086f9891",
      "fact-input-manifest:sha256:9f202e6282751682b16c378a8da37eb071db51aa3c977da7fa1d0541dbd4b792"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-10T12:08:00+00:00",
    "invalidation": null,
    "is_hard_constraint": false,
    "locked_quantity": 0,
    "no_chase": false,
    "object_type": "action_plan",
    "position_precondition": "none",
    "pressure": null,
    "reason_codes": [],
    "research_only": true,
    "risk_overlay": "none",
    "sellable_quantity": 0,
    "setup_type": "watch_or_reject",
    "source": "v2_minimal_pipeline",
    "structure_stage": "downtrend"
  }
]
```

## Execution Plan

```json
{
  "action_type": "no_action",
  "entry_band": null,
  "executable": false,
  "reason_codes": [
    "no_candidate"
  ],
  "research_only": true
}
```

## T1 Plan

```json
{
  "flat_open": "no_action",
  "high_open": "no_action",
  "low_open": "no_action"
}
```

## Review Hooks

```json
[
  {
    "reason_codes": [],
    "status": "pending"
  }
]
```

## Canonical Objects

```json
[
  {
    "object_id": "2026-09-10-close-20260910T120800000000Z:no-action",
    "object_type": "action_plan",
    "version": 2
  }
]
```

## Source Dates

```json
{
  "facts": "2026-09-10",
  "signal": "2026-09-10"
}
```

## Evidence Refs

```json
[
  "source-history:000001.SH:hithink:2026-09-10T10:05:28.086116+00:00",
  "source-history:000426.SZ:hithink:2026-09-10T10:05:39.688515+00:00",
  "source-history:000603.SZ:hithink:2026-09-10T10:05:37.992834+00:00",
  "source-history:002156.SZ:hithink:2026-09-10T10:05:47.878559+00:00",
  "source-history:002185.SZ:hithink:2026-09-10T10:05:42.983264+00:00",
  "source-history:002837.SZ:hithink:2026-09-10T10:05:49.462492+00:00",
  "source-history:159516.SZ:hithink:2026-09-10T10:05:36.337912+00:00",
  "source-history:159652.SZ:hithink:2026-09-10T10:05:34.665608+00:00",
  "source-history:600183.SH:hithink:2026-09-10T10:05:44.549212+00:00",
  "source-history:600584.SH:hithink:2026-09-10T10:05:46.284540+00:00",
  "source-history:601899.SH:hithink:2026-09-10T10:05:41.393995+00:00",
  "source-history:885530.TI:hithink:2026-09-10T10:05:51.038550+00:00",
  "source-history:885552.TI:hithink:2026-09-10T10:05:52.659152+00:00",
  "source-history:885756.TI:hithink:2026-09-10T10:05:54.315540+00:00",
  "source-history:886044.TI:hithink:2026-09-10T10:05:57.576886+00:00",
  "universe-manifest:sha256:852f30d4fd331009e72b6a1b8966f29ee834c7c1aa515a301413ea9e89133adf",
  "fact:000001.SH:hithink:daily_history:2026-09-10:none",
  "raw:sha256:e0574e921e88c33add44b9776bff1601ea925f93f3e8edb40e8f518a79564b20",
  "fact:000426.SZ:hithink:daily_history:2026-09-10:forward",
  "raw:sha256:50de5517e0a751cc3ccc3fd3ab2df5d79ebe1a5bc849e82e79e8cc7225342ee6",
  "fact:000603.SZ:hithink:daily_history:2026-09-10:forward",
  "raw:sha256:d67e127c89db4b4be73f6db512b96128e8341783d060438143a0cd1c80d03c3d",
  "fact:002156.SZ:hithink:daily_history:2026-09-10:forward",
  "raw:sha256:e8b3ba589390604cbccbf75aa93ce0adaa0486cc686fb00bfa0e54a989cc67b8",
  "fact:002185.SZ:hithink:daily_history:2026-09-10:forward",
  "raw:sha256:c2bef4b4637ad0e95411c9197fd115044eebcf1b04c8b837071e8b73854dbdc6",
  "fact:002837.SZ:hithink:daily_history:2026-09-10:forward",
  "raw:sha256:77b9707d544121b39b11cbf9c9ff8a3448d3a225baab54d3f7f5bd2cd147bd94",
  "fact:159516.SZ:hithink:daily_history:2026-09-10:none",
  "raw:sha256:73d10f9d3fc2d7ef1632975a2610296bbfdca131a3129423aaa4b7b7e37487b9",
  "fact:159652.SZ:hithink:daily_history:2026-09-10:none",
  "raw:sha256:d7b0864807eb24d67e680f30762eb7fe163e3b30628ea4fa09a004ea0173da12",
  "fact:600183.SH:hithink:daily_history:2026-09-10:forward",
  "raw:sha256:8c2cb55e8a24d844853823bbc69fb441e31d05cff0dc839898a2454efbccdc31",
  "fact:600584.SH:hithink:daily_history:2026-09-10:forward",
  "raw:sha256:1b9db29156371eddb2392c2e4e770846270d4932d1a8d0ce76d6434ab93d248e",
  "fact:601899.SH:hithink:daily_history:2026-09-10:forward",
  "raw:sha256:b1cf02b4a445cbf1f102d2704abf251a9cb851a8f44015f66431d8c973163b7d",
  "fact:885530.TI:hithink:daily_history:2026-09-10:none",
  "raw:sha256:97ea129ec5d693e4d68a62d24c018a48f02f347f9e99a627c9fe20450cbbfc3c",
  "fact:885552.TI:hithink:daily_history:2026-09-10:none",
  "raw:sha256:b7185865bf1237b0714a1146238cc3487b953d9d619a7a450286c65bc87f0685",
  "fact:885756.TI:hithink:daily_history:2026-09-10:none",
  "raw:sha256:5077d392ced5f7de3316c68777edb9d7a17d7553eb0970ee869d5d3e327eedc9",
  "fact:886044.TI:hithink:daily_history:2026-09-10:none",
  "raw:sha256:5f8b4fec610d630fd0bd1575e8797fad40d8c3c357846ae89cb87b59086f9891",
  "fact-input-manifest:sha256:9f202e6282751682b16c378a8da37eb071db51aa3c977da7fa1d0541dbd4b792"
]
```

## Transition History

```json
[
  {
    "at": "2026-09-10T20:08:00+08:00",
    "from": "created",
    "to": "data_checked"
  },
  {
    "at": "2026-09-10T20:08:00+08:00",
    "from": "data_checked",
    "to": "features_ready"
  },
  {
    "at": "2026-09-10T20:08:00+08:00",
    "from": "features_ready",
    "to": "candidates_generated"
  },
  {
    "at": "2026-09-10T20:08:00+08:00",
    "from": "candidates_generated",
    "to": "risk_covered"
  },
  {
    "at": "2026-09-10T20:08:00+08:00",
    "from": "risk_covered",
    "to": "portfolio_resolved"
  },
  {
    "at": "2026-09-10T20:08:00+08:00",
    "from": "portfolio_resolved",
    "to": "plan_published"
  },
  {
    "at": "2026-09-10T20:08:00+08:00",
    "from": "plan_published",
    "to": "review_pending"
  }
]
```

## Account Constraints

```json
{
  "cash_available": 0,
  "locked_quantity": 0,
  "sellable_quantity": 0
}
```