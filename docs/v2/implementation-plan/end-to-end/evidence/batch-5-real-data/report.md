# Decision Bundle

## Overview

```json
{
  "input_manifest_hash": "sha256:7770f7bb01ef8e5907b738ab593bc1bfe35a524df80c1ad7a6bb955cc2da302f",
  "lifecycle_scope": null,
  "offline": true,
  "preregistration_artifact": null,
  "report_id": "2026-09-15-intraday-20260915T043656488840Z",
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
        "as_of": "2026-09-15T03:25:11.531839+00:00",
        "asset_type": "index",
        "checked_at": "2026-09-15T03:25:11.531839+00:00",
        "close": 3885.33,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "000001.SH:hithink:daily_history:2026-09-14:none",
        "high": 3895.51,
        "low": 3867.02,
        "open": 3867.02,
        "raw_content_hash": "sha256:be9f09ab89356b336d3b2e15cd51a82b71d9321cdea6a50106a20d444d37fc05",
        "raw_metadata": {
          "content_hash": "sha256:be9f09ab89356b336d3b2e15cd51a82b71d9321cdea6a50106a20d444d37fc05",
          "endpoint": "index.history",
          "request_key": "history:000001.SH:2026-09-09:2026-09-15",
          "requested_at": "2026-09-15T01:45:29.207643+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/eef776e3c3fb3ba8-20260915T014529207490Z-bf9ece5df9c74b29a8608075f8f1bcee.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-15T01:45:29.207643+00:00",
        "source": "hithink",
        "thscode": "000001.SH",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 779281250000.0,
        "volume": 45888892000
      },
      {
        "as_of": "2026-09-15T03:25:25.319134+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-15T03:25:25.319134+00:00",
        "close": 35.41,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "000426.SZ:hithink:daily_history:2026-09-14:forward",
        "high": 35.95,
        "low": 35.01,
        "open": 35.2,
        "raw_content_hash": "sha256:5e3d361f00775ba17b8d8957b39a8ae9fd5e724ed66eb3813e864b38e79bd2ae",
        "raw_metadata": {
          "content_hash": "sha256:5e3d361f00775ba17b8d8957b39a8ae9fd5e724ed66eb3813e864b38e79bd2ae",
          "endpoint": "market.history",
          "request_key": "history:000426.SZ:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T03:25:25.291211+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/bcff59849f2c19c9-20260915T032525291012Z-d376c9f423b14eff8520d79d931917f6.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-15T03:25:25.291211+00:00",
        "source": "hithink",
        "thscode": "000426.SZ",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 1279439449.54,
        "volume": 36018262
      },
      {
        "as_of": "2026-09-15T03:25:22.618722+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-15T03:25:22.618722+00:00",
        "close": 33.5,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "000603.SZ:hithink:daily_history:2026-09-14:forward",
        "high": 34.08,
        "low": 32.63,
        "open": 32.63,
        "raw_content_hash": "sha256:7348f735e37af87d94f253c7e63ad9a9779f74e554909c7d59907d67e917e571",
        "raw_metadata": {
          "content_hash": "sha256:7348f735e37af87d94f253c7e63ad9a9779f74e554909c7d59907d67e917e571",
          "endpoint": "market.history",
          "request_key": "history:000603.SZ:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T03:25:22.583808+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/bb5abe0e59a9df97-20260915T032522583649Z-2fc957c342eb4b9dbaa87bdf62cf534c.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-15T03:25:22.583808+00:00",
        "source": "hithink",
        "thscode": "000603.SZ",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 681816721.72,
        "volume": 20328533
      },
      {
        "as_of": "2026-09-15T03:25:39.954844+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-15T03:25:39.954844+00:00",
        "close": 56.78,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002156.SZ:hithink:daily_history:2026-09-14:forward",
        "high": 57.88,
        "low": 56.33,
        "open": 57.3,
        "raw_content_hash": "sha256:1578f25c0a2a3a5f037777df60b3805a4ab6e02749a0936c68b01a0a9eb1b61f",
        "raw_metadata": {
          "content_hash": "sha256:1578f25c0a2a3a5f037777df60b3805a4ab6e02749a0936c68b01a0a9eb1b61f",
          "endpoint": "market.history",
          "request_key": "history:002156.SZ:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T03:25:39.919928+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/15a6141b890a06a6-20260915T032539919735Z-6707fc8600b44114807d90086ba2edb6.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-15T03:25:39.919928+00:00",
        "source": "hithink",
        "thscode": "002156.SZ",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 2131515848.31,
        "volume": 37374315
      },
      {
        "as_of": "2026-09-15T03:25:31.470521+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-15T03:25:31.470521+00:00",
        "close": 16.0,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002185.SZ:hithink:daily_history:2026-09-14:forward",
        "high": 16.2,
        "low": 15.65,
        "open": 15.94,
        "raw_content_hash": "sha256:ab9e7545e1e8472b18f942b961f1207c1a887b748a580d4dd71e0a69bcbbf83b",
        "raw_metadata": {
          "content_hash": "sha256:ab9e7545e1e8472b18f942b961f1207c1a887b748a580d4dd71e0a69bcbbf83b",
          "endpoint": "market.history",
          "request_key": "history:002185.SZ:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T03:25:31.420960+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/7e465b81ae0f7461-20260915T032531420766Z-5585955c00f147119b9f72da47f15c63.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-15T03:25:31.420960+00:00",
        "source": "hithink",
        "thscode": "002185.SZ",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 1826024662.99,
        "volume": 114469038
      },
      {
        "as_of": "2026-09-15T03:25:42.060779+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-15T03:25:42.060779+00:00",
        "close": 60.01,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002837.SZ:hithink:daily_history:2026-09-14:forward",
        "high": 61.18,
        "low": 58.68,
        "open": 60.26,
        "raw_content_hash": "sha256:3bc5da7045725acb9775ef98651a8d337ff3b4cea282acefb663a966ce0b1bd2",
        "raw_metadata": {
          "content_hash": "sha256:3bc5da7045725acb9775ef98651a8d337ff3b4cea282acefb663a966ce0b1bd2",
          "endpoint": "market.history",
          "request_key": "history:002837.SZ:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T03:25:42.034490+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/9951842e7658f300-20260915T032542034331Z-c59d127b9c964d858e7b0a276f87dab8.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-15T03:25:42.034490+00:00",
        "source": "hithink",
        "thscode": "002837.SZ",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 1700266350.54,
        "volume": 28439468
      },
      {
        "as_of": "2026-09-15T03:25:20.297432+00:00",
        "asset_type": "etf",
        "checked_at": "2026-09-15T03:25:20.297432+00:00",
        "close": 0.648,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "159516.SZ:hithink:daily_history:2026-09-14:none",
        "high": 0.655,
        "low": 0.636,
        "open": 0.642,
        "raw_content_hash": "sha256:c0f7f8d686f72ec0224caad3a3a74843f37a66f0870638f3fc4230b0cf9877be",
        "raw_metadata": {
          "content_hash": "sha256:c0f7f8d686f72ec0224caad3a3a74843f37a66f0870638f3fc4230b0cf9877be",
          "endpoint": "fund.history",
          "request_key": "history:159516.SZ:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T03:25:20.261044+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/fund.history/eefbc4676d1edec0-20260915T032520260777Z-a959159606a049c4bb48a817fb99f843.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-15T03:25:20.261044+00:00",
        "source": "hithink",
        "thscode": "159516.SZ",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 1920595800.0,
        "volume": 2973910200
      },
      {
        "as_of": "2026-09-15T03:25:18.167157+00:00",
        "asset_type": "etf",
        "checked_at": "2026-09-15T03:25:18.167157+00:00",
        "close": 1.572,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "159652.SZ:hithink:daily_history:2026-09-14:none",
        "high": 1.584,
        "low": 1.557,
        "open": 1.558,
        "raw_content_hash": "sha256:fa66a48c12ad6e0d29fe10a4e4c361d042146912e32fa3f85702cd4b7d83db1c",
        "raw_metadata": {
          "content_hash": "sha256:fa66a48c12ad6e0d29fe10a4e4c361d042146912e32fa3f85702cd4b7d83db1c",
          "endpoint": "fund.history",
          "request_key": "history:159652.SZ:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T03:25:18.141048+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/fund.history/808e6e4a8071d305-20260915T032518140802Z-3b5670a9aaa04bffbbb6419f3da3e301.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-15T03:25:18.141048+00:00",
        "source": "hithink",
        "thscode": "159652.SZ",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 120800631.0,
        "volume": 76853500
      },
      {
        "as_of": "2026-09-15T03:25:34.711378+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-15T03:25:34.711378+00:00",
        "close": 146.0,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "600183.SH:hithink:daily_history:2026-09-14:forward",
        "high": 149.88,
        "low": 141.1,
        "open": 144.55,
        "raw_content_hash": "sha256:ff4f522cbe41f81a882ac9bdae97dfc1034c4cc461823734d82715e209bc4308",
        "raw_metadata": {
          "content_hash": "sha256:ff4f522cbe41f81a882ac9bdae97dfc1034c4cc461823734d82715e209bc4308",
          "endpoint": "market.history",
          "request_key": "history:600183.SH:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T03:25:34.683415+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/c2f614eb6e2c50f3-20260915T032534683262Z-f5b13cd406b54458b9211cf435d10a20.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-15T03:25:34.683415+00:00",
        "source": "hithink",
        "thscode": "600183.SH",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 7997110338.53,
        "volume": 54672025
      },
      {
        "as_of": "2026-09-15T03:25:37.404844+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-15T03:25:37.404844+00:00",
        "close": 66.33,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "600584.SH:hithink:daily_history:2026-09-14:forward",
        "high": 67.37,
        "low": 65.57,
        "open": 66.8,
        "raw_content_hash": "sha256:0868a92ad65ad559aa0ebbbbc8bb0f67abcee6668ef81e58c75f8c9fd5ed7190",
        "raw_metadata": {
          "content_hash": "sha256:0868a92ad65ad559aa0ebbbbc8bb0f67abcee6668ef81e58c75f8c9fd5ed7190",
          "endpoint": "market.history",
          "request_key": "history:600584.SH:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T03:25:37.371923+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/9b8f2e284995b4a4-20260915T032537371747Z-7a0d909208e94ff0b5936d6273e78abd.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-15T03:25:37.371923+00:00",
        "source": "hithink",
        "thscode": "600584.SH",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 3044906725.8,
        "volume": 45855158
      },
      {
        "as_of": "2026-09-15T03:25:29.397876+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-15T03:25:29.397876+00:00",
        "close": 32.25,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "601899.SH:hithink:daily_history:2026-09-14:forward",
        "high": 32.49,
        "low": 31.7,
        "open": 31.78,
        "raw_content_hash": "sha256:3d6a77aef7909058d8ca8d6a5a1e11a14114d6780f87eafb800839aee2a09b62",
        "raw_metadata": {
          "content_hash": "sha256:3d6a77aef7909058d8ca8d6a5a1e11a14114d6780f87eafb800839aee2a09b62",
          "endpoint": "market.history",
          "request_key": "history:601899.SH:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T03:25:29.368034+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/5960ea2c97c15c09-20260915T032529367801Z-86c409f2609346c2889e853cb2aca93e.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-15T03:25:29.368034+00:00",
        "source": "hithink",
        "thscode": "601899.SH",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 4990561574.91,
        "volume": 154805285
      },
      {
        "as_of": "2026-09-15T03:25:43.484145+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-15T03:25:43.484145+00:00",
        "close": 3668.903,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885530.TI:hithink:daily_history:2026-09-14:none",
        "high": 3690.047,
        "low": 3634.344,
        "open": 3638.479,
        "raw_content_hash": "sha256:6a7418844534f5eb8c58c0d7bd9cef939444efc235402d98eb6b18c4f135206d",
        "raw_metadata": {
          "content_hash": "sha256:6a7418844534f5eb8c58c0d7bd9cef939444efc235402d98eb6b18c4f135206d",
          "endpoint": "index.history",
          "request_key": "history:885530.TI:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T01:46:00.653326+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/f1e8a9feadc2be9a-20260915T014600653093Z-9ef35a67fcd64d17b2367fc45b480e9f.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-15T01:46:00.653326+00:00",
        "source": "hithink",
        "thscode": "885530.TI",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 42709041000.0,
        "volume": 2748229800
      },
      {
        "as_of": "2026-09-15T03:25:45.065403+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-15T03:25:45.065403+00:00",
        "close": 3430.553,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885552.TI:hithink:daily_history:2026-09-14:none",
        "high": 3442.205,
        "low": 3377.525,
        "open": 3388.9,
        "raw_content_hash": "sha256:af07a08930d6675235661ba5e9786f60be6c3ae75053f9d66f13cfde03a262d9",
        "raw_metadata": {
          "content_hash": "sha256:af07a08930d6675235661ba5e9786f60be6c3ae75053f9d66f13cfde03a262d9",
          "endpoint": "index.history",
          "request_key": "history:885552.TI:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T01:46:03.661098+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/0f5c29b77adf572f-20260915T014603660944Z-4ea002a365914ecf84920faffd10d773.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-15T01:46:03.661098+00:00",
        "source": "hithink",
        "thscode": "885552.TI",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 89838557000.0,
        "volume": 5184265600
      },
      {
        "as_of": "2026-09-15T03:25:46.531546+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-15T03:25:46.531546+00:00",
        "close": 4777.828,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885756.TI:hithink:daily_history:2026-09-14:none",
        "high": 4804.215,
        "low": 4667.837,
        "open": 4699.912,
        "raw_content_hash": "sha256:6f741df20af4b909256722995e99af8b4cbfa0d4b516ee181cba4a68088c0b8c",
        "raw_metadata": {
          "content_hash": "sha256:6f741df20af4b909256722995e99af8b4cbfa0d4b516ee181cba4a68088c0b8c",
          "endpoint": "index.history",
          "request_key": "history:885756.TI:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T01:46:06.378756+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/5d1036bc361c1b63-20260915T014606378277Z-e0571983358949d0b46cf5caa3b5bee1.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-15T01:46:06.378756+00:00",
        "source": "hithink",
        "thscode": "885756.TI",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 603202100000.0,
        "volume": 16373777000
      },
      {
        "as_of": "2026-09-15T03:25:49.762919+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-15T03:25:49.762919+00:00",
        "close": 2185.997,
        "data_date": "2026-09-14",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "886044.TI:hithink:daily_history:2026-09-14:none",
        "high": 2199.265,
        "low": 2137.639,
        "open": 2153.622,
        "raw_content_hash": "sha256:839a68f657628a405d6e42f7abaea58491ff91be813a3fcf64a653f1b3be9c40",
        "raw_metadata": {
          "content_hash": "sha256:839a68f657628a405d6e42f7abaea58491ff91be813a3fcf64a653f1b3be9c40",
          "endpoint": "index.history",
          "request_key": "history:886044.TI:2025-08-11:2026-09-15",
          "requested_at": "2026-09-15T01:46:13.935784+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/95817cbe33c49f8e-20260915T014613935595Z-18bcb6c1d7b34a7f8af1ad2eb5984707.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-15T01:46:13.935784+00:00",
        "source": "hithink",
        "thscode": "886044.TI",
        "timestamp_ms": 1789315200000,
        "timezone": "Asia/Shanghai",
        "turnover": 183070670000.0,
        "volume": 5215170400
      }
    ],
    "manifest_digest": "sha256:7770f7bb01ef8e5907b738ab593bc1bfe35a524df80c1ad7a6bb955cc2da302f",
    "run_id": "2026-09-15-intraday-20260915T043656488840Z",
    "time_context": {
      "as_of": "2026-09-15T11:30:00+08:00",
      "checked_at": "2026-09-15T12:36:56.488840+08:00",
      "session": "intraday",
      "trade_date": "2026-09-15"
    },
    "trade_date": "2026-09-15",
    "universe_digest": "sha256:81df6a87e6204de0f14ba1d5d1f336d4b1ca527b4617e4b12f62928af0e34505"
  },
  "reason_codes": [],
  "source_gates": {
    "v2-point-in-time-source:2026-09-15:intraday": {
      "adjustment_mode": null,
      "data_date": "2026-09-15",
      "error_refs": [],
      "evidence_refs": [
        "source-history:000001.SH:hithink:2026-09-15T03:25:11.531839+00:00",
        "source-history:000426.SZ:hithink:2026-09-15T03:25:25.319134+00:00",
        "source-history:000603.SZ:hithink:2026-09-15T03:25:22.618722+00:00",
        "source-history:002156.SZ:hithink:2026-09-15T03:25:39.954844+00:00",
        "source-history:002185.SZ:hithink:2026-09-15T03:25:31.470521+00:00",
        "source-history:002837.SZ:hithink:2026-09-15T03:25:42.060779+00:00",
        "source-history:159516.SZ:hithink:2026-09-15T03:25:20.297432+00:00",
        "source-history:159652.SZ:hithink:2026-09-15T03:25:18.167157+00:00",
        "source-history:600183.SH:hithink:2026-09-15T03:25:34.711378+00:00",
        "source-history:600584.SH:hithink:2026-09-15T03:25:37.404844+00:00",
        "source-history:601899.SH:hithink:2026-09-15T03:25:29.397876+00:00",
        "source-history:885530.TI:hithink:2026-09-15T03:25:43.484145+00:00",
        "source-history:885552.TI:hithink:2026-09-15T03:25:45.065403+00:00",
        "source-history:885756.TI:hithink:2026-09-15T03:25:46.531546+00:00",
        "source-history:886044.TI:hithink:2026-09-15T03:25:49.762919+00:00",
        "universe-manifest:sha256:81df6a87e6204de0f14ba1d5d1f336d4b1ca527b4617e4b12f62928af0e34505",
        "fact:000001.SH:hithink:daily_history:2026-09-14:none",
        "raw:sha256:be9f09ab89356b336d3b2e15cd51a82b71d9321cdea6a50106a20d444d37fc05",
        "fact:000426.SZ:hithink:daily_history:2026-09-14:forward",
        "raw:sha256:5e3d361f00775ba17b8d8957b39a8ae9fd5e724ed66eb3813e864b38e79bd2ae",
        "fact:000603.SZ:hithink:daily_history:2026-09-14:forward",
        "raw:sha256:7348f735e37af87d94f253c7e63ad9a9779f74e554909c7d59907d67e917e571",
        "fact:002156.SZ:hithink:daily_history:2026-09-14:forward",
        "raw:sha256:1578f25c0a2a3a5f037777df60b3805a4ab6e02749a0936c68b01a0a9eb1b61f",
        "fact:002185.SZ:hithink:daily_history:2026-09-14:forward",
        "raw:sha256:ab9e7545e1e8472b18f942b961f1207c1a887b748a580d4dd71e0a69bcbbf83b",
        "fact:002837.SZ:hithink:daily_history:2026-09-14:forward",
        "raw:sha256:3bc5da7045725acb9775ef98651a8d337ff3b4cea282acefb663a966ce0b1bd2",
        "fact:159516.SZ:hithink:daily_history:2026-09-14:none",
        "raw:sha256:c0f7f8d686f72ec0224caad3a3a74843f37a66f0870638f3fc4230b0cf9877be",
        "fact:159652.SZ:hithink:daily_history:2026-09-14:none",
        "raw:sha256:fa66a48c12ad6e0d29fe10a4e4c361d042146912e32fa3f85702cd4b7d83db1c",
        "fact:600183.SH:hithink:daily_history:2026-09-14:forward",
        "raw:sha256:ff4f522cbe41f81a882ac9bdae97dfc1034c4cc461823734d82715e209bc4308",
        "fact:600584.SH:hithink:daily_history:2026-09-14:forward",
        "raw:sha256:0868a92ad65ad559aa0ebbbbc8bb0f67abcee6668ef81e58c75f8c9fd5ed7190",
        "fact:601899.SH:hithink:daily_history:2026-09-14:forward",
        "raw:sha256:3d6a77aef7909058d8ca8d6a5a1e11a14114d6780f87eafb800839aee2a09b62",
        "fact:885530.TI:hithink:daily_history:2026-09-14:none",
        "raw:sha256:6a7418844534f5eb8c58c0d7bd9cef939444efc235402d98eb6b18c4f135206d",
        "fact:885552.TI:hithink:daily_history:2026-09-14:none",
        "raw:sha256:af07a08930d6675235661ba5e9786f60be6c3ae75053f9d66f13cfde03a262d9",
        "fact:885756.TI:hithink:daily_history:2026-09-14:none",
        "raw:sha256:6f741df20af4b909256722995e99af8b4cbfa0d4b516ee181cba4a68088c0b8c",
        "fact:886044.TI:hithink:daily_history:2026-09-14:none",
        "raw:sha256:839a68f657628a405d6e42f7abaea58491ff91be813a3fcf64a653f1b3be9c40",
        "fact-input-manifest:sha256:7770f7bb01ef8e5907b738ab593bc1bfe35a524df80c1ad7a6bb955cc2da302f"
      ],
      "gate_id": "v2-point-in-time-source:2026-09-15:intraday",
      "last_success_at": "2026-09-15T03:25:49.762919+00:00",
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
  "trade_date": "2026-09-15"
}
```

## Sector State

```json
{
  "status": "unknown",
  "trade_date": "2026-09-15"
}
```

## Strategy Candidates

```json
[
  {
    "action_type": "no_action",
    "candidate_id": "600183.SH:2026-09-15:acceleration_climax_diagnostic",
    "classification": "watch_only",
    "code": "600183.SH",
    "evidence_refs": [
      "fact:600183.SH:2026-09-15",
      "artifact:signal-scan:sha256:bbf85257f0a33bc489141f7bb9f46d488441ac5e44fdf3ce2a62d78af401ee35"
    ],
    "high_position": true,
    "name": "600183.SH",
    "reason_codes": [
      "overextended",
      "no_chase"
    ],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [
        "sector"
      ],
      "evidence_refs": [
        "fact:600183.SH:2026-09-15",
        "artifact:signal-scan:sha256:bbf85257f0a33bc489141f7bb9f46d488441ac5e44fdf3ce2a62d78af401ee35"
      ],
      "generated_at": "2026-09-15T04:36:56.488840+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "acceleration_risk",
      "reason_codes": [
        "sector_retreat"
      ],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-15",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-15T03:25:11.531839+00:00",
          "source-history:000426.SZ:hithink:2026-09-15T03:25:25.319134+00:00",
          "source-history:000603.SZ:hithink:2026-09-15T03:25:22.618722+00:00",
          "source-history:002156.SZ:hithink:2026-09-15T03:25:39.954844+00:00",
          "source-history:002185.SZ:hithink:2026-09-15T03:25:31.470521+00:00",
          "source-history:002837.SZ:hithink:2026-09-15T03:25:42.060779+00:00",
          "source-history:159516.SZ:hithink:2026-09-15T03:25:20.297432+00:00",
          "source-history:159652.SZ:hithink:2026-09-15T03:25:18.167157+00:00",
          "source-history:600183.SH:hithink:2026-09-15T03:25:34.711378+00:00",
          "source-history:600584.SH:hithink:2026-09-15T03:25:37.404844+00:00",
          "source-history:601899.SH:hithink:2026-09-15T03:25:29.397876+00:00",
          "source-history:885530.TI:hithink:2026-09-15T03:25:43.484145+00:00",
          "source-history:885552.TI:hithink:2026-09-15T03:25:45.065403+00:00",
          "source-history:885756.TI:hithink:2026-09-15T03:25:46.531546+00:00",
          "source-history:886044.TI:hithink:2026-09-15T03:25:49.762919+00:00",
          "universe-manifest:sha256:81df6a87e6204de0f14ba1d5d1f336d4b1ca527b4617e4b12f62928af0e34505",
          "fact:000001.SH:hithink:daily_history:2026-09-14:none",
          "raw:sha256:be9f09ab89356b336d3b2e15cd51a82b71d9321cdea6a50106a20d444d37fc05",
          "fact:000426.SZ:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:5e3d361f00775ba17b8d8957b39a8ae9fd5e724ed66eb3813e864b38e79bd2ae",
          "fact:000603.SZ:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:7348f735e37af87d94f253c7e63ad9a9779f74e554909c7d59907d67e917e571",
          "fact:002156.SZ:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:1578f25c0a2a3a5f037777df60b3805a4ab6e02749a0936c68b01a0a9eb1b61f",
          "fact:002185.SZ:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:ab9e7545e1e8472b18f942b961f1207c1a887b748a580d4dd71e0a69bcbbf83b",
          "fact:002837.SZ:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:3bc5da7045725acb9775ef98651a8d337ff3b4cea282acefb663a966ce0b1bd2",
          "fact:159516.SZ:hithink:daily_history:2026-09-14:none",
          "raw:sha256:c0f7f8d686f72ec0224caad3a3a74843f37a66f0870638f3fc4230b0cf9877be",
          "fact:159652.SZ:hithink:daily_history:2026-09-14:none",
          "raw:sha256:fa66a48c12ad6e0d29fe10a4e4c361d042146912e32fa3f85702cd4b7d83db1c",
          "fact:600183.SH:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:ff4f522cbe41f81a882ac9bdae97dfc1034c4cc461823734d82715e209bc4308",
          "fact:600584.SH:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:0868a92ad65ad559aa0ebbbbc8bb0f67abcee6668ef81e58c75f8c9fd5ed7190",
          "fact:601899.SH:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:3d6a77aef7909058d8ca8d6a5a1e11a14114d6780f87eafb800839aee2a09b62",
          "fact:885530.TI:hithink:daily_history:2026-09-14:none",
          "raw:sha256:6a7418844534f5eb8c58c0d7bd9cef939444efc235402d98eb6b18c4f135206d",
          "fact:885552.TI:hithink:daily_history:2026-09-14:none",
          "raw:sha256:af07a08930d6675235661ba5e9786f60be6c3ae75053f9d66f13cfde03a262d9",
          "fact:885756.TI:hithink:daily_history:2026-09-14:none",
          "raw:sha256:6f741df20af4b909256722995e99af8b4cbfa0d4b516ee181cba4a68088c0b8c",
          "fact:886044.TI:hithink:daily_history:2026-09-14:none",
          "raw:sha256:839a68f657628a405d6e42f7abaea58491ff91be813a3fcf64a653f1b3be9c40",
          "fact-input-manifest:sha256:7770f7bb01ef8e5907b738ab593bc1bfe35a524df80c1ad7a6bb955cc2da302f"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-15:intraday",
        "last_success_at": "2026-09-15T03:25:49.762919+00:00",
        "reason": "point-in-time source observations and facts are available",
        "reason_codes": [],
        "source_identity": [
          "hithink:hithink-finance:forward",
          "hithink:hithink-finance:none"
        ],
        "status": "available"
      },
      "status": "downgrade"
    },
    "sector_retreat": true,
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "strategy_id": "acceleration_climax_diagnostic",
    "strategy_version": "legacy-observation-adapter-v1",
    "structure_stage": "trend_reclaim"
  },
  {
    "candidate_id": "600183.SH:2026-09-15:trend_reclaim_vwap",
    "classification": "watch_only",
    "code": "600183.SH",
    "evidence_refs": [
      "fact:600183.SH:2026-09-15"
    ],
    "invalidation_price": 125.47,
    "name": "600183.SH",
    "reason_codes": [
      "missing_required:intraday_vwap,new_low_15m,new_low_30m",
      "condition_unknown:reclaimed_vwap",
      "condition_unknown:intraday_not_making_new_low",
      "condition_failed:market_tailwind",
      "condition_failed:sector_sync"
    ],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:600183.SH:2026-09-15"
      ],
      "generated_at": "2026-09-15T04:36:56.488840+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-15",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-15T03:25:11.531839+00:00",
          "source-history:000426.SZ:hithink:2026-09-15T03:25:25.319134+00:00",
          "source-history:000603.SZ:hithink:2026-09-15T03:25:22.618722+00:00",
          "source-history:002156.SZ:hithink:2026-09-15T03:25:39.954844+00:00",
          "source-history:002185.SZ:hithink:2026-09-15T03:25:31.470521+00:00",
          "source-history:002837.SZ:hithink:2026-09-15T03:25:42.060779+00:00",
          "source-history:159516.SZ:hithink:2026-09-15T03:25:20.297432+00:00",
          "source-history:159652.SZ:hithink:2026-09-15T03:25:18.167157+00:00",
          "source-history:600183.SH:hithink:2026-09-15T03:25:34.711378+00:00",
          "source-history:600584.SH:hithink:2026-09-15T03:25:37.404844+00:00",
          "source-history:601899.SH:hithink:2026-09-15T03:25:29.397876+00:00",
          "source-history:885530.TI:hithink:2026-09-15T03:25:43.484145+00:00",
          "source-history:885552.TI:hithink:2026-09-15T03:25:45.065403+00:00",
          "source-history:885756.TI:hithink:2026-09-15T03:25:46.531546+00:00",
          "source-history:886044.TI:hithink:2026-09-15T03:25:49.762919+00:00",
          "universe-manifest:sha256:81df6a87e6204de0f14ba1d5d1f336d4b1ca527b4617e4b12f62928af0e34505",
          "fact:000001.SH:hithink:daily_history:2026-09-14:none",
          "raw:sha256:be9f09ab89356b336d3b2e15cd51a82b71d9321cdea6a50106a20d444d37fc05",
          "fact:000426.SZ:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:5e3d361f00775ba17b8d8957b39a8ae9fd5e724ed66eb3813e864b38e79bd2ae",
          "fact:000603.SZ:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:7348f735e37af87d94f253c7e63ad9a9779f74e554909c7d59907d67e917e571",
          "fact:002156.SZ:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:1578f25c0a2a3a5f037777df60b3805a4ab6e02749a0936c68b01a0a9eb1b61f",
          "fact:002185.SZ:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:ab9e7545e1e8472b18f942b961f1207c1a887b748a580d4dd71e0a69bcbbf83b",
          "fact:002837.SZ:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:3bc5da7045725acb9775ef98651a8d337ff3b4cea282acefb663a966ce0b1bd2",
          "fact:159516.SZ:hithink:daily_history:2026-09-14:none",
          "raw:sha256:c0f7f8d686f72ec0224caad3a3a74843f37a66f0870638f3fc4230b0cf9877be",
          "fact:159652.SZ:hithink:daily_history:2026-09-14:none",
          "raw:sha256:fa66a48c12ad6e0d29fe10a4e4c361d042146912e32fa3f85702cd4b7d83db1c",
          "fact:600183.SH:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:ff4f522cbe41f81a882ac9bdae97dfc1034c4cc461823734d82715e209bc4308",
          "fact:600584.SH:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:0868a92ad65ad559aa0ebbbbc8bb0f67abcee6668ef81e58c75f8c9fd5ed7190",
          "fact:601899.SH:hithink:daily_history:2026-09-14:forward",
          "raw:sha256:3d6a77aef7909058d8ca8d6a5a1e11a14114d6780f87eafb800839aee2a09b62",
          "fact:885530.TI:hithink:daily_history:2026-09-14:none",
          "raw:sha256:6a7418844534f5eb8c58c0d7bd9cef939444efc235402d98eb6b18c4f135206d",
          "fact:885552.TI:hithink:daily_history:2026-09-14:none",
          "raw:sha256:af07a08930d6675235661ba5e9786f60be6c3ae75053f9d66f13cfde03a262d9",
          "fact:885756.TI:hithink:daily_history:2026-09-14:none",
          "raw:sha256:6f741df20af4b909256722995e99af8b4cbfa0d4b516ee181cba4a68088c0b8c",
          "fact:886044.TI:hithink:daily_history:2026-09-14:none",
          "raw:sha256:839a68f657628a405d6e42f7abaea58491ff91be813a3fcf64a653f1b3be9c40",
          "fact-input-manifest:sha256:7770f7bb01ef8e5907b738ab593bc1bfe35a524df80c1ad7a6bb955cc2da302f"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-15:intraday",
        "last_success_at": "2026-09-15T03:25:49.762919+00:00",
        "reason": "point-in-time source observations and facts are available",
        "reason_codes": [],
        "source_identity": [
          "hithink:hithink-finance:forward",
          "hithink:hithink-finance:none"
        ],
        "status": "available"
      },
      "status": "none"
    },
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-15"
          ],
          "name": "trend_structure",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-15"
          ],
          "name": "ma5_and_ma20_turn_up",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-15"
          ],
          "name": "price_at_ma60",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-15"
          ],
          "name": "reclaimed_vwap",
          "reason_code": "condition_unknown:reclaimed_vwap",
          "required": true,
          "state": "unknown"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-15"
          ],
          "name": "intraday_not_making_new_low",
          "reason_code": "condition_unknown:intraday_not_making_new_low",
          "required": true,
          "state": "unknown"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-15"
          ],
          "name": "market_tailwind",
          "reason_code": "condition_failed:market_tailwind",
          "required": true,
          "state": "failed"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-15"
          ],
          "name": "sector_sync",
          "reason_code": "condition_failed:sector_sync",
          "required": true,
          "state": "failed"
        }
      ],
      "invalidation_price": 125.47,
      "no_chase": false,
      "reason_codes": [
        "missing_required:intraday_vwap,new_low_15m,new_low_30m",
        "condition_unknown:reclaimed_vwap",
        "condition_unknown:intraday_not_making_new_low",
        "condition_failed:market_tailwind",
        "condition_failed:sector_sync"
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
      "trigger_price": 148.386,
      "veto": [
        "vwap_failure",
        "sector_retreat"
      ]
    },
    "setup_status": "reject",
    "setup_type": "trend_reclaim_vwap",
    "strategy_id": "v2_trend_reclaim_vwap",
    "strategy_version": "batch4",
    "structure_rule": "trend_reclaim",
    "structure_stage": "trend_reclaim",
    "structure_transition": "stage_candidate",
    "trigger_price": 148.386
  }
]
```

## Position Actions

```json
[
  {
    "account_id": null,
    "action_plan_id": "2026-09-15-intraday-20260915T043656488840Z:600183.SH:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-15T04:36:56.488840+00:00",
    "candidate_id": "600183.SH:2026-09-15:trend_reclaim_vwap",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": null,
    "data_date": "2026-09-15",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:600183.SH:2026-09-15"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-15T04:36:56.488840+00:00",
    "invalidation": 125.47,
    "is_hard_constraint": false,
    "locked_quantity": 0,
    "no_chase": false,
    "object_type": "action_plan",
    "position_precondition": "flat_or_budget_confirmed",
    "pressure": null,
    "reason_codes": [],
    "research_only": true,
    "risk_overlay": "none",
    "sellable_quantity": 0,
    "setup_type": "trend_reclaim_vwap",
    "source": "v2_risk_conflict_pipeline",
    "structure_stage": "trend_reclaim"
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
    "object_id": "2026-09-15-intraday-20260915T043656488840Z:600183.SH:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  }
]
```

## Source Dates

```json
{
  "facts": "2026-09-15",
  "signal": "2026-09-15"
}
```

## Evidence Refs

```json
[
  "source-history:000001.SH:hithink:2026-09-15T03:25:11.531839+00:00",
  "source-history:000426.SZ:hithink:2026-09-15T03:25:25.319134+00:00",
  "source-history:000603.SZ:hithink:2026-09-15T03:25:22.618722+00:00",
  "source-history:002156.SZ:hithink:2026-09-15T03:25:39.954844+00:00",
  "source-history:002185.SZ:hithink:2026-09-15T03:25:31.470521+00:00",
  "source-history:002837.SZ:hithink:2026-09-15T03:25:42.060779+00:00",
  "source-history:159516.SZ:hithink:2026-09-15T03:25:20.297432+00:00",
  "source-history:159652.SZ:hithink:2026-09-15T03:25:18.167157+00:00",
  "source-history:600183.SH:hithink:2026-09-15T03:25:34.711378+00:00",
  "source-history:600584.SH:hithink:2026-09-15T03:25:37.404844+00:00",
  "source-history:601899.SH:hithink:2026-09-15T03:25:29.397876+00:00",
  "source-history:885530.TI:hithink:2026-09-15T03:25:43.484145+00:00",
  "source-history:885552.TI:hithink:2026-09-15T03:25:45.065403+00:00",
  "source-history:885756.TI:hithink:2026-09-15T03:25:46.531546+00:00",
  "source-history:886044.TI:hithink:2026-09-15T03:25:49.762919+00:00",
  "universe-manifest:sha256:81df6a87e6204de0f14ba1d5d1f336d4b1ca527b4617e4b12f62928af0e34505",
  "fact:000001.SH:hithink:daily_history:2026-09-14:none",
  "raw:sha256:be9f09ab89356b336d3b2e15cd51a82b71d9321cdea6a50106a20d444d37fc05",
  "fact:000426.SZ:hithink:daily_history:2026-09-14:forward",
  "raw:sha256:5e3d361f00775ba17b8d8957b39a8ae9fd5e724ed66eb3813e864b38e79bd2ae",
  "fact:000603.SZ:hithink:daily_history:2026-09-14:forward",
  "raw:sha256:7348f735e37af87d94f253c7e63ad9a9779f74e554909c7d59907d67e917e571",
  "fact:002156.SZ:hithink:daily_history:2026-09-14:forward",
  "raw:sha256:1578f25c0a2a3a5f037777df60b3805a4ab6e02749a0936c68b01a0a9eb1b61f",
  "fact:002185.SZ:hithink:daily_history:2026-09-14:forward",
  "raw:sha256:ab9e7545e1e8472b18f942b961f1207c1a887b748a580d4dd71e0a69bcbbf83b",
  "fact:002837.SZ:hithink:daily_history:2026-09-14:forward",
  "raw:sha256:3bc5da7045725acb9775ef98651a8d337ff3b4cea282acefb663a966ce0b1bd2",
  "fact:159516.SZ:hithink:daily_history:2026-09-14:none",
  "raw:sha256:c0f7f8d686f72ec0224caad3a3a74843f37a66f0870638f3fc4230b0cf9877be",
  "fact:159652.SZ:hithink:daily_history:2026-09-14:none",
  "raw:sha256:fa66a48c12ad6e0d29fe10a4e4c361d042146912e32fa3f85702cd4b7d83db1c",
  "fact:600183.SH:hithink:daily_history:2026-09-14:forward",
  "raw:sha256:ff4f522cbe41f81a882ac9bdae97dfc1034c4cc461823734d82715e209bc4308",
  "fact:600584.SH:hithink:daily_history:2026-09-14:forward",
  "raw:sha256:0868a92ad65ad559aa0ebbbbc8bb0f67abcee6668ef81e58c75f8c9fd5ed7190",
  "fact:601899.SH:hithink:daily_history:2026-09-14:forward",
  "raw:sha256:3d6a77aef7909058d8ca8d6a5a1e11a14114d6780f87eafb800839aee2a09b62",
  "fact:885530.TI:hithink:daily_history:2026-09-14:none",
  "raw:sha256:6a7418844534f5eb8c58c0d7bd9cef939444efc235402d98eb6b18c4f135206d",
  "fact:885552.TI:hithink:daily_history:2026-09-14:none",
  "raw:sha256:af07a08930d6675235661ba5e9786f60be6c3ae75053f9d66f13cfde03a262d9",
  "fact:885756.TI:hithink:daily_history:2026-09-14:none",
  "raw:sha256:6f741df20af4b909256722995e99af8b4cbfa0d4b516ee181cba4a68088c0b8c",
  "fact:886044.TI:hithink:daily_history:2026-09-14:none",
  "raw:sha256:839a68f657628a405d6e42f7abaea58491ff91be813a3fcf64a653f1b3be9c40",
  "fact-input-manifest:sha256:7770f7bb01ef8e5907b738ab593bc1bfe35a524df80c1ad7a6bb955cc2da302f"
]
```

## Transition History

```json
[
  {
    "at": "2026-09-15T12:36:56.488840+08:00",
    "from": "created",
    "to": "data_checked"
  },
  {
    "at": "2026-09-15T12:36:56.488840+08:00",
    "from": "data_checked",
    "to": "features_ready"
  },
  {
    "at": "2026-09-15T12:36:56.488840+08:00",
    "from": "features_ready",
    "to": "candidates_generated"
  },
  {
    "at": "2026-09-15T12:36:56.488840+08:00",
    "from": "candidates_generated",
    "to": "risk_covered"
  },
  {
    "at": "2026-09-15T12:36:56.488840+08:00",
    "from": "risk_covered",
    "to": "portfolio_resolved"
  },
  {
    "at": "2026-09-15T12:36:56.488840+08:00",
    "from": "portfolio_resolved",
    "to": "plan_published"
  },
  {
    "at": "2026-09-15T12:36:56.488840+08:00",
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