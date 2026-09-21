# Decision Bundle

## Overview

```json
{
  "input_manifest_hash": "sha256:cfc88e6e30938e18395934af6981c374c75b21bdf1ce06baea8ca1bce47010e9",
  "lifecycle_scope": null,
  "offline": true,
  "preregistration_artifact": null,
  "report_id": "2026-09-21-close-20260921T075922171923Z",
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
        "as_of": "2026-09-21T07:32:43.889829+00:00",
        "asset_type": "index",
        "checked_at": "2026-09-21T07:32:43.889829+00:00",
        "close": 3932.26,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "000001.SH:hithink:daily_history:2026-09-21:none",
        "high": 3934.3,
        "low": 3918.13,
        "open": 3920.27,
        "raw_content_hash": "sha256:175adb3a2c2e317e9fd6b3ea069da70b1d808e8a835f62cb4f15c554c1cf0dba",
        "raw_metadata": {
          "content_hash": "sha256:175adb3a2c2e317e9fd6b3ea069da70b1d808e8a835f62cb4f15c554c1cf0dba",
          "endpoint": "index.history",
          "request_key": "history:000001.SH:2026-09-09:2026-09-21",
          "requested_at": "2026-09-21T02:31:13.083328+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/8c82b1df73933a6a-20260921T023113083155Z-8bef94b77aea40a7bcc2f13c2bb30e6a.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-21T02:31:13.083328+00:00",
        "source": "hithink",
        "thscode": "000001.SH",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 477396580000.0,
        "volume": 23436105000
      },
      {
        "as_of": "2026-09-21T07:33:00.436322+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-21T07:33:00.436322+00:00",
        "close": 34.93,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "000426.SZ:hithink:daily_history:2026-09-21:forward",
        "high": 35.99,
        "low": 34.67,
        "open": 35.5,
        "raw_content_hash": "sha256:51c35d1aa7d186148a4a56a257af5f386e8b308c8b2aaf3e0e687dec7d46e042",
        "raw_metadata": {
          "content_hash": "sha256:51c35d1aa7d186148a4a56a257af5f386e8b308c8b2aaf3e0e687dec7d46e042",
          "endpoint": "market.history",
          "request_key": "history:000426.SZ:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T07:33:00.407070+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/951b2a45e939da96-20260921T073300406840Z-b8321efda26840efb9d17ec5ff036d04.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-21T07:33:00.407070+00:00",
        "source": "hithink",
        "thscode": "000426.SZ",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 1325019948.95,
        "volume": 37590295
      },
      {
        "as_of": "2026-09-21T07:32:55.916448+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-21T07:32:55.916448+00:00",
        "close": 34.18,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "000603.SZ:hithink:daily_history:2026-09-21:forward",
        "high": 35.18,
        "low": 34.08,
        "open": 34.75,
        "raw_content_hash": "sha256:b1b64509b13be630f7d3801e9873e12e74ac7e75eb49fce9145452b41c7fa6c7",
        "raw_metadata": {
          "content_hash": "sha256:b1b64509b13be630f7d3801e9873e12e74ac7e75eb49fce9145452b41c7fa6c7",
          "endpoint": "market.history",
          "request_key": "history:000603.SZ:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T07:32:55.721251+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/45eaa47bd8abd581-20260921T073255721049Z-40b52741e2e4425e83d2d994b14845e2.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-21T07:32:55.721251+00:00",
        "source": "hithink",
        "thscode": "000603.SZ",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 1008111980.5,
        "volume": 29204295
      },
      {
        "as_of": "2026-09-21T07:33:16.442354+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-21T07:33:16.442354+00:00",
        "close": 61.18,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002156.SZ:hithink:daily_history:2026-09-21:forward",
        "high": 61.98,
        "low": 60.7,
        "open": 61.9,
        "raw_content_hash": "sha256:4b000dd8c091430c0a2a573ac8bdda26fec3c6c140035bdc78384032856c1855",
        "raw_metadata": {
          "content_hash": "sha256:4b000dd8c091430c0a2a573ac8bdda26fec3c6c140035bdc78384032856c1855",
          "endpoint": "market.history",
          "request_key": "history:002156.SZ:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T07:33:16.412578+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/235def243fe00f34-20260921T073316412422Z-e807790fff2345189044875f25a510d8.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-21T07:33:16.412578+00:00",
        "source": "hithink",
        "thscode": "002156.SZ",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 4542612330.43,
        "volume": 74131912
      },
      {
        "as_of": "2026-09-21T07:33:06.891930+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-21T07:33:06.891930+00:00",
        "close": 18.55,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002185.SZ:hithink:daily_history:2026-09-21:forward",
        "high": 18.83,
        "low": 18.24,
        "open": 18.68,
        "raw_content_hash": "sha256:ea55f7b1fcc763bfdbd117953819fe0559c278106c80c6862813641d9b46fdc2",
        "raw_metadata": {
          "content_hash": "sha256:ea55f7b1fcc763bfdbd117953819fe0559c278106c80c6862813641d9b46fdc2",
          "endpoint": "market.history",
          "request_key": "history:002185.SZ:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T07:33:06.850649+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/cb2e64e2e3c5f5c8-20260921T073306850434Z-cea1a133de194b7db534c695948d516f.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-21T07:33:06.850649+00:00",
        "source": "hithink",
        "thscode": "002185.SZ",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 10709142821.38,
        "volume": 579522397
      },
      {
        "as_of": "2026-09-21T07:33:19.155954+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-21T07:33:19.155954+00:00",
        "close": 62.23,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002837.SZ:hithink:daily_history:2026-09-21:forward",
        "high": 63.65,
        "low": 62.02,
        "open": 63.5,
        "raw_content_hash": "sha256:d0be882b4fb51070a96a82aa2026a6507b7ed70cf2c031b92df023d8cbeebb81",
        "raw_metadata": {
          "content_hash": "sha256:d0be882b4fb51070a96a82aa2026a6507b7ed70cf2c031b92df023d8cbeebb81",
          "endpoint": "market.history",
          "request_key": "history:002837.SZ:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T07:33:19.131833+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/d79f678392a5c6fd-20260921T073319131682Z-750533a847c743bf8a6d58da0f5da101.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-21T07:33:19.131833+00:00",
        "source": "hithink",
        "thscode": "002837.SZ",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 2155496915.29,
        "volume": 34447654
      },
      {
        "as_of": "2026-09-21T07:32:52.966827+00:00",
        "asset_type": "etf",
        "checked_at": "2026-09-21T07:32:52.966827+00:00",
        "close": 0.724,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "159516.SZ:hithink:daily_history:2026-09-21:none",
        "high": 0.737,
        "low": 0.719,
        "open": 0.735,
        "raw_content_hash": "sha256:2f73b91b66198bd459ee66be11dc1a4a851c2444a0860dea238a5871df3bebd3",
        "raw_metadata": {
          "content_hash": "sha256:2f73b91b66198bd459ee66be11dc1a4a851c2444a0860dea238a5871df3bebd3",
          "endpoint": "fund.history",
          "request_key": "history:159516.SZ:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T07:32:52.943299+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/fund.history/23d8e88f28f9411e-20260921T073252943041Z-b0fc05373d8140d3bb207592304db2a2.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-21T07:32:52.943299+00:00",
        "source": "hithink",
        "thscode": "159516.SZ",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 2912222900.0,
        "volume": 4010802300
      },
      {
        "as_of": "2026-09-21T07:32:51.054210+00:00",
        "asset_type": "etf",
        "checked_at": "2026-09-21T07:32:51.054210+00:00",
        "close": 1.558,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "159652.SZ:hithink:daily_history:2026-09-21:none",
        "high": 1.572,
        "low": 1.549,
        "open": 1.56,
        "raw_content_hash": "sha256:660c4c4ed8c7bb3230382c3f4e2d245a2b31d74eac01eeaea74beb8e20c7cfe1",
        "raw_metadata": {
          "content_hash": "sha256:660c4c4ed8c7bb3230382c3f4e2d245a2b31d74eac01eeaea74beb8e20c7cfe1",
          "endpoint": "fund.history",
          "request_key": "history:159652.SZ:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T07:32:51.022972+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/fund.history/cc82c949e01a72cd-20260921T073251022588Z-26ab9655db884997ab7aed86c848f737.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-21T07:32:51.022972+00:00",
        "source": "hithink",
        "thscode": "159652.SZ",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 167618910.0,
        "volume": 107625300
      },
      {
        "as_of": "2026-09-21T07:33:12.351135+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-21T07:33:12.351135+00:00",
        "close": 146.27,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "600183.SH:hithink:daily_history:2026-09-21:forward",
        "high": 149.99,
        "low": 143.61,
        "open": 145.0,
        "raw_content_hash": "sha256:cb30286be1d6235fde52c38262e835d553e638314d8a37ad914216ebcdc3ed98",
        "raw_metadata": {
          "content_hash": "sha256:cb30286be1d6235fde52c38262e835d553e638314d8a37ad914216ebcdc3ed98",
          "endpoint": "market.history",
          "request_key": "history:600183.SH:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T07:33:12.322088+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/643f417fda4fcbc7-20260921T073312321845Z-a9f8ee4df1f4495ab35dfc349cca0d69.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-21T07:33:12.322088+00:00",
        "source": "hithink",
        "thscode": "600183.SH",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 9839620941.21,
        "volume": 67053393
      },
      {
        "as_of": "2026-09-21T07:33:14.340955+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-21T07:33:14.340955+00:00",
        "close": 72.22,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "600584.SH:hithink:daily_history:2026-09-21:forward",
        "high": 73.35,
        "low": 71.33,
        "open": 73.1,
        "raw_content_hash": "sha256:3935c57e3acc24227ccc4a9fb9ed2bca12ad33bfc141890900bf6e2e7294c953",
        "raw_metadata": {
          "content_hash": "sha256:3935c57e3acc24227ccc4a9fb9ed2bca12ad33bfc141890900bf6e2e7294c953",
          "endpoint": "market.history",
          "request_key": "history:600584.SH:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T07:33:14.309987+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/5954d96f5e5964a0-20260921T073314309629Z-e39a4934af5740e3b10099049a8f74c4.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-21T07:33:14.309987+00:00",
        "source": "hithink",
        "thscode": "600584.SH",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 8327649192.66,
        "volume": 115341766
      },
      {
        "as_of": "2026-09-21T07:33:03.158331+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-21T07:33:03.158331+00:00",
        "close": 31.3,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "601899.SH:hithink:daily_history:2026-09-21:forward",
        "high": 31.7,
        "low": 31.07,
        "open": 31.48,
        "raw_content_hash": "sha256:fc6a59785c409fa7087fe8965351b5dfb0917ff8e024acb0899074fc093ec773",
        "raw_metadata": {
          "content_hash": "sha256:fc6a59785c409fa7087fe8965351b5dfb0917ff8e024acb0899074fc093ec773",
          "endpoint": "market.history",
          "request_key": "history:601899.SH:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T07:33:03.119777+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/d7b842f14382ed87-20260921T073303119566Z-76705d55bfd64249baf20683ddab6684.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-21T07:33:03.119777+00:00",
        "source": "hithink",
        "thscode": "601899.SH",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 3550155732.96,
        "volume": 113246626
      },
      {
        "as_of": "2026-09-21T07:33:20.416295+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-21T07:33:20.416295+00:00",
        "close": 3676.426,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885530.TI:hithink:daily_history:2026-09-21:none",
        "high": 3683.097,
        "low": 3664.407,
        "open": 3664.407,
        "raw_content_hash": "sha256:e6be020edcc49849787a5bafa5bdc6538b1383503a898cd9be09aa0dd877637b",
        "raw_metadata": {
          "content_hash": "sha256:e6be020edcc49849787a5bafa5bdc6538b1383503a898cd9be09aa0dd877637b",
          "endpoint": "index.history",
          "request_key": "history:885530.TI:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T02:32:19.667200+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/aa08a8d205f42b61-20260921T023219666998Z-a80a7fcea4be4fb1bc9eea6f98f2c2e5.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-21T02:32:19.667200+00:00",
        "source": "hithink",
        "thscode": "885530.TI",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 17452468000.0,
        "volume": 1160801700
      },
      {
        "as_of": "2026-09-21T07:33:21.686549+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-21T07:33:21.686549+00:00",
        "close": 3489.701,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885552.TI:hithink:daily_history:2026-09-21:none",
        "high": 3496.066,
        "low": 3469.923,
        "open": 3469.923,
        "raw_content_hash": "sha256:762ce03c7d686b1b9df9190c94169ddbf2c44c70a8c4820cf1e118fa71c58ab2",
        "raw_metadata": {
          "content_hash": "sha256:762ce03c7d686b1b9df9190c94169ddbf2c44c70a8c4820cf1e118fa71c58ab2",
          "endpoint": "index.history",
          "request_key": "history:885552.TI:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T02:32:29.326603+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/6dc753338f01e46f-20260921T023229326333Z-c2db77313e6b4772b74d7340ea742339.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-21T02:32:29.326603+00:00",
        "source": "hithink",
        "thscode": "885552.TI",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 49354172000.0,
        "volume": 2403536900
      },
      {
        "as_of": "2026-09-21T07:33:23.005657+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-21T07:33:23.005657+00:00",
        "close": 5073.64,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885756.TI:hithink:daily_history:2026-09-21:none",
        "high": 5094.912,
        "low": 5055.371,
        "open": 5055.371,
        "raw_content_hash": "sha256:e6d6cf618dad5fa7fc6ca069f93181ea104abb8f90384ed9e5aa066f196a7fae",
        "raw_metadata": {
          "content_hash": "sha256:e6d6cf618dad5fa7fc6ca069f93181ea104abb8f90384ed9e5aa066f196a7fae",
          "endpoint": "index.history",
          "request_key": "history:885756.TI:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T02:32:31.141969+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/8c5118387f3fa0e2-20260921T023231141783Z-0a810852a6384857bde4e7cc7cfc3f17.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-21T02:32:31.141969+00:00",
        "source": "hithink",
        "thscode": "885756.TI",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 435469340000.0,
        "volume": 11316116600
      },
      {
        "as_of": "2026-09-21T07:33:28.342429+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-21T07:33:28.342429+00:00",
        "close": 2291.388,
        "data_date": "2026-09-21",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "886044.TI:hithink:daily_history:2026-09-21:none",
        "high": 2303.468,
        "low": 2280.051,
        "open": 2280.051,
        "raw_content_hash": "sha256:484c097713e0587beef5f409b9fadc7848d2fd6445871b6c0a6d141bfd3b10f4",
        "raw_metadata": {
          "content_hash": "sha256:484c097713e0587beef5f409b9fadc7848d2fd6445871b6c0a6d141bfd3b10f4",
          "endpoint": "index.history",
          "request_key": "history:886044.TI:2025-08-17:2026-09-21",
          "requested_at": "2026-09-21T02:32:40.778062+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/cd89e45c2cf35344-20260921T023240777862Z-17aedd9d706046f0918a7b1cf71b84af.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-21T02:32:40.778062+00:00",
        "source": "hithink",
        "thscode": "886044.TI",
        "timestamp_ms": 1789920000000,
        "timezone": "Asia/Shanghai",
        "turnover": 117780837000.0,
        "volume": 3160660300
      }
    ],
    "manifest_digest": "sha256:cfc88e6e30938e18395934af6981c374c75b21bdf1ce06baea8ca1bce47010e9",
    "run_id": "2026-09-21-close-20260921T075922171923Z",
    "time_context": {
      "as_of": "2026-09-21T15:05:00+08:00",
      "checked_at": "2026-09-21T15:59:22.171923+08:00",
      "session": "close",
      "trade_date": "2026-09-21"
    },
    "trade_date": "2026-09-21",
    "universe_digest": "sha256:9fd027d4bed04b326c29b07283d46a362264d02388216d01f92dd49a83683f30"
  },
  "reason_codes": [],
  "source_gates": {
    "v2-point-in-time-source:2026-09-21:close": {
      "adjustment_mode": null,
      "data_date": "2026-09-21",
      "error_refs": [],
      "evidence_refs": [
        "source-history:000001.SH:hithink:2026-09-21T07:32:43.947447+00:00",
        "source-history:000426.SZ:hithink:2026-09-21T07:33:01.888443+00:00",
        "source-history:000603.SZ:hithink:2026-09-21T07:32:59.163757+00:00",
        "source-history:002156.SZ:hithink:2026-09-21T07:33:17.798463+00:00",
        "source-history:002185.SZ:hithink:2026-09-21T07:33:08.064231+00:00",
        "source-history:002837.SZ:hithink:2026-09-21T07:33:20.041145+00:00",
        "source-history:159516.SZ:hithink:2026-09-21T07:32:54.470554+00:00",
        "source-history:159652.SZ:hithink:2026-09-21T07:32:52.111187+00:00",
        "source-history:600183.SH:hithink:2026-09-21T07:33:13.459028+00:00",
        "source-history:600584.SH:hithink:2026-09-21T07:33:15.553124+00:00",
        "source-history:601899.SH:hithink:2026-09-21T07:33:04.285182+00:00",
        "source-history:885530.TI:hithink:2026-09-21T07:33:21.260029+00:00",
        "source-history:885552.TI:hithink:2026-09-21T07:33:22.522332+00:00",
        "source-history:885756.TI:hithink:2026-09-21T07:33:24.936674+00:00",
        "source-history:886044.TI:hithink:2026-09-21T07:33:29.530472+00:00",
        "universe-manifest:sha256:9fd027d4bed04b326c29b07283d46a362264d02388216d01f92dd49a83683f30",
        "fact:000001.SH:hithink:daily_history:2026-09-21:none",
        "raw:sha256:175adb3a2c2e317e9fd6b3ea069da70b1d808e8a835f62cb4f15c554c1cf0dba",
        "fact:000426.SZ:hithink:daily_history:2026-09-21:forward",
        "raw:sha256:51c35d1aa7d186148a4a56a257af5f386e8b308c8b2aaf3e0e687dec7d46e042",
        "fact:000603.SZ:hithink:daily_history:2026-09-21:forward",
        "raw:sha256:b1b64509b13be630f7d3801e9873e12e74ac7e75eb49fce9145452b41c7fa6c7",
        "fact:002156.SZ:hithink:daily_history:2026-09-21:forward",
        "raw:sha256:4b000dd8c091430c0a2a573ac8bdda26fec3c6c140035bdc78384032856c1855",
        "fact:002185.SZ:hithink:daily_history:2026-09-21:forward",
        "raw:sha256:ea55f7b1fcc763bfdbd117953819fe0559c278106c80c6862813641d9b46fdc2",
        "fact:002837.SZ:hithink:daily_history:2026-09-21:forward",
        "raw:sha256:d0be882b4fb51070a96a82aa2026a6507b7ed70cf2c031b92df023d8cbeebb81",
        "fact:159516.SZ:hithink:daily_history:2026-09-21:none",
        "raw:sha256:2f73b91b66198bd459ee66be11dc1a4a851c2444a0860dea238a5871df3bebd3",
        "fact:159652.SZ:hithink:daily_history:2026-09-21:none",
        "raw:sha256:660c4c4ed8c7bb3230382c3f4e2d245a2b31d74eac01eeaea74beb8e20c7cfe1",
        "fact:600183.SH:hithink:daily_history:2026-09-21:forward",
        "raw:sha256:cb30286be1d6235fde52c38262e835d553e638314d8a37ad914216ebcdc3ed98",
        "fact:600584.SH:hithink:daily_history:2026-09-21:forward",
        "raw:sha256:3935c57e3acc24227ccc4a9fb9ed2bca12ad33bfc141890900bf6e2e7294c953",
        "fact:601899.SH:hithink:daily_history:2026-09-21:forward",
        "raw:sha256:fc6a59785c409fa7087fe8965351b5dfb0917ff8e024acb0899074fc093ec773",
        "fact:885530.TI:hithink:daily_history:2026-09-21:none",
        "raw:sha256:e6be020edcc49849787a5bafa5bdc6538b1383503a898cd9be09aa0dd877637b",
        "fact:885552.TI:hithink:daily_history:2026-09-21:none",
        "raw:sha256:762ce03c7d686b1b9df9190c94169ddbf2c44c70a8c4820cf1e118fa71c58ab2",
        "fact:885756.TI:hithink:daily_history:2026-09-21:none",
        "raw:sha256:e6d6cf618dad5fa7fc6ca069f93181ea104abb8f90384ed9e5aa066f196a7fae",
        "fact:886044.TI:hithink:daily_history:2026-09-21:none",
        "raw:sha256:484c097713e0587beef5f409b9fadc7848d2fd6445871b6c0a6d141bfd3b10f4",
        "fact-input-manifest:sha256:cfc88e6e30938e18395934af6981c374c75b21bdf1ce06baea8ca1bce47010e9"
      ],
      "gate_id": "v2-point-in-time-source:2026-09-21:close",
      "last_success_at": "2026-09-21T07:33:29.530472+00:00",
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
  "trade_date": "2026-09-21"
}
```

## Sector State

```json
{
  "status": "unknown",
  "trade_date": "2026-09-21"
}
```

## Strategy Candidates

```json
[
  {
    "candidate_id": "000426.SZ:2026-09-21:watch_or_reject",
    "classification": "watch_only",
    "code": "000426.SZ",
    "current_price": 34.93,
    "evidence_refs": [
      "fact:000426.SZ:2026-09-21"
    ],
    "invalidation_price": 34.58,
    "name": "000426.SZ",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:000426.SZ:2026-09-21"
      ],
      "generated_at": "2026-09-21T07:59:22.171923+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-21",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-21T07:32:43.947447+00:00",
          "source-history:000426.SZ:hithink:2026-09-21T07:33:01.888443+00:00",
          "source-history:000603.SZ:hithink:2026-09-21T07:32:59.163757+00:00",
          "source-history:002156.SZ:hithink:2026-09-21T07:33:17.798463+00:00",
          "source-history:002185.SZ:hithink:2026-09-21T07:33:08.064231+00:00",
          "source-history:002837.SZ:hithink:2026-09-21T07:33:20.041145+00:00",
          "source-history:159516.SZ:hithink:2026-09-21T07:32:54.470554+00:00",
          "source-history:159652.SZ:hithink:2026-09-21T07:32:52.111187+00:00",
          "source-history:600183.SH:hithink:2026-09-21T07:33:13.459028+00:00",
          "source-history:600584.SH:hithink:2026-09-21T07:33:15.553124+00:00",
          "source-history:601899.SH:hithink:2026-09-21T07:33:04.285182+00:00",
          "source-history:885530.TI:hithink:2026-09-21T07:33:21.260029+00:00",
          "source-history:885552.TI:hithink:2026-09-21T07:33:22.522332+00:00",
          "source-history:885756.TI:hithink:2026-09-21T07:33:24.936674+00:00",
          "source-history:886044.TI:hithink:2026-09-21T07:33:29.530472+00:00",
          "universe-manifest:sha256:9fd027d4bed04b326c29b07283d46a362264d02388216d01f92dd49a83683f30",
          "fact:000001.SH:hithink:daily_history:2026-09-21:none",
          "raw:sha256:175adb3a2c2e317e9fd6b3ea069da70b1d808e8a835f62cb4f15c554c1cf0dba",
          "fact:000426.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:51c35d1aa7d186148a4a56a257af5f386e8b308c8b2aaf3e0e687dec7d46e042",
          "fact:000603.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:b1b64509b13be630f7d3801e9873e12e74ac7e75eb49fce9145452b41c7fa6c7",
          "fact:002156.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:4b000dd8c091430c0a2a573ac8bdda26fec3c6c140035bdc78384032856c1855",
          "fact:002185.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:ea55f7b1fcc763bfdbd117953819fe0559c278106c80c6862813641d9b46fdc2",
          "fact:002837.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:d0be882b4fb51070a96a82aa2026a6507b7ed70cf2c031b92df023d8cbeebb81",
          "fact:159516.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:2f73b91b66198bd459ee66be11dc1a4a851c2444a0860dea238a5871df3bebd3",
          "fact:159652.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:660c4c4ed8c7bb3230382c3f4e2d245a2b31d74eac01eeaea74beb8e20c7cfe1",
          "fact:600183.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:cb30286be1d6235fde52c38262e835d553e638314d8a37ad914216ebcdc3ed98",
          "fact:600584.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:3935c57e3acc24227ccc4a9fb9ed2bca12ad33bfc141890900bf6e2e7294c953",
          "fact:601899.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:fc6a59785c409fa7087fe8965351b5dfb0917ff8e024acb0899074fc093ec773",
          "fact:885530.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6be020edcc49849787a5bafa5bdc6538b1383503a898cd9be09aa0dd877637b",
          "fact:885552.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:762ce03c7d686b1b9df9190c94169ddbf2c44c70a8c4820cf1e118fa71c58ab2",
          "fact:885756.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6d6cf618dad5fa7fc6ca069f93181ea104abb8f90384ed9e5aa066f196a7fae",
          "fact:886044.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:484c097713e0587beef5f409b9fadc7848d2fd6445871b6c0a6d141bfd3b10f4",
          "fact-input-manifest:sha256:cfc88e6e30938e18395934af6981c374c75b21bdf1ce06baea8ca1bce47010e9"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-21:close",
        "last_success_at": "2026-09-21T07:33:29.530472+00:00",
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
    "role": "trading",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:000426.SZ:2026-09-21"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 34.58,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 37.878,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "strategy_id": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 37.878
  },
  {
    "candidate_id": "000603.SZ:2026-09-21:watch_or_reject",
    "classification": "watch_only",
    "code": "000603.SZ",
    "current_price": 34.18,
    "evidence_refs": [
      "fact:000603.SZ:2026-09-21"
    ],
    "invalidation_price": 32.83,
    "name": "000603.SZ",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:000603.SZ:2026-09-21"
      ],
      "generated_at": "2026-09-21T07:59:22.171923+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-21",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-21T07:32:43.947447+00:00",
          "source-history:000426.SZ:hithink:2026-09-21T07:33:01.888443+00:00",
          "source-history:000603.SZ:hithink:2026-09-21T07:32:59.163757+00:00",
          "source-history:002156.SZ:hithink:2026-09-21T07:33:17.798463+00:00",
          "source-history:002185.SZ:hithink:2026-09-21T07:33:08.064231+00:00",
          "source-history:002837.SZ:hithink:2026-09-21T07:33:20.041145+00:00",
          "source-history:159516.SZ:hithink:2026-09-21T07:32:54.470554+00:00",
          "source-history:159652.SZ:hithink:2026-09-21T07:32:52.111187+00:00",
          "source-history:600183.SH:hithink:2026-09-21T07:33:13.459028+00:00",
          "source-history:600584.SH:hithink:2026-09-21T07:33:15.553124+00:00",
          "source-history:601899.SH:hithink:2026-09-21T07:33:04.285182+00:00",
          "source-history:885530.TI:hithink:2026-09-21T07:33:21.260029+00:00",
          "source-history:885552.TI:hithink:2026-09-21T07:33:22.522332+00:00",
          "source-history:885756.TI:hithink:2026-09-21T07:33:24.936674+00:00",
          "source-history:886044.TI:hithink:2026-09-21T07:33:29.530472+00:00",
          "universe-manifest:sha256:9fd027d4bed04b326c29b07283d46a362264d02388216d01f92dd49a83683f30",
          "fact:000001.SH:hithink:daily_history:2026-09-21:none",
          "raw:sha256:175adb3a2c2e317e9fd6b3ea069da70b1d808e8a835f62cb4f15c554c1cf0dba",
          "fact:000426.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:51c35d1aa7d186148a4a56a257af5f386e8b308c8b2aaf3e0e687dec7d46e042",
          "fact:000603.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:b1b64509b13be630f7d3801e9873e12e74ac7e75eb49fce9145452b41c7fa6c7",
          "fact:002156.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:4b000dd8c091430c0a2a573ac8bdda26fec3c6c140035bdc78384032856c1855",
          "fact:002185.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:ea55f7b1fcc763bfdbd117953819fe0559c278106c80c6862813641d9b46fdc2",
          "fact:002837.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:d0be882b4fb51070a96a82aa2026a6507b7ed70cf2c031b92df023d8cbeebb81",
          "fact:159516.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:2f73b91b66198bd459ee66be11dc1a4a851c2444a0860dea238a5871df3bebd3",
          "fact:159652.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:660c4c4ed8c7bb3230382c3f4e2d245a2b31d74eac01eeaea74beb8e20c7cfe1",
          "fact:600183.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:cb30286be1d6235fde52c38262e835d553e638314d8a37ad914216ebcdc3ed98",
          "fact:600584.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:3935c57e3acc24227ccc4a9fb9ed2bca12ad33bfc141890900bf6e2e7294c953",
          "fact:601899.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:fc6a59785c409fa7087fe8965351b5dfb0917ff8e024acb0899074fc093ec773",
          "fact:885530.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6be020edcc49849787a5bafa5bdc6538b1383503a898cd9be09aa0dd877637b",
          "fact:885552.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:762ce03c7d686b1b9df9190c94169ddbf2c44c70a8c4820cf1e118fa71c58ab2",
          "fact:885756.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6d6cf618dad5fa7fc6ca069f93181ea104abb8f90384ed9e5aa066f196a7fae",
          "fact:886044.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:484c097713e0587beef5f409b9fadc7848d2fd6445871b6c0a6d141bfd3b10f4",
          "fact-input-manifest:sha256:cfc88e6e30938e18395934af6981c374c75b21bdf1ce06baea8ca1bce47010e9"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-21:close",
        "last_success_at": "2026-09-21T07:33:29.530472+00:00",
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
    "role": "trading",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:000603.SZ:2026-09-21"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 32.83,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 35.493,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "strategy_id": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 35.493
  },
  {
    "candidate_id": "002156.SZ:2026-09-21:watch_or_reject",
    "classification": "watch_only",
    "code": "002156.SZ",
    "current_price": 61.18,
    "evidence_refs": [
      "fact:002156.SZ:2026-09-21"
    ],
    "invalidation_price": 56.78,
    "name": "002156.SZ",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:002156.SZ:2026-09-21"
      ],
      "generated_at": "2026-09-21T07:59:22.171923+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-21",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-21T07:32:43.947447+00:00",
          "source-history:000426.SZ:hithink:2026-09-21T07:33:01.888443+00:00",
          "source-history:000603.SZ:hithink:2026-09-21T07:32:59.163757+00:00",
          "source-history:002156.SZ:hithink:2026-09-21T07:33:17.798463+00:00",
          "source-history:002185.SZ:hithink:2026-09-21T07:33:08.064231+00:00",
          "source-history:002837.SZ:hithink:2026-09-21T07:33:20.041145+00:00",
          "source-history:159516.SZ:hithink:2026-09-21T07:32:54.470554+00:00",
          "source-history:159652.SZ:hithink:2026-09-21T07:32:52.111187+00:00",
          "source-history:600183.SH:hithink:2026-09-21T07:33:13.459028+00:00",
          "source-history:600584.SH:hithink:2026-09-21T07:33:15.553124+00:00",
          "source-history:601899.SH:hithink:2026-09-21T07:33:04.285182+00:00",
          "source-history:885530.TI:hithink:2026-09-21T07:33:21.260029+00:00",
          "source-history:885552.TI:hithink:2026-09-21T07:33:22.522332+00:00",
          "source-history:885756.TI:hithink:2026-09-21T07:33:24.936674+00:00",
          "source-history:886044.TI:hithink:2026-09-21T07:33:29.530472+00:00",
          "universe-manifest:sha256:9fd027d4bed04b326c29b07283d46a362264d02388216d01f92dd49a83683f30",
          "fact:000001.SH:hithink:daily_history:2026-09-21:none",
          "raw:sha256:175adb3a2c2e317e9fd6b3ea069da70b1d808e8a835f62cb4f15c554c1cf0dba",
          "fact:000426.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:51c35d1aa7d186148a4a56a257af5f386e8b308c8b2aaf3e0e687dec7d46e042",
          "fact:000603.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:b1b64509b13be630f7d3801e9873e12e74ac7e75eb49fce9145452b41c7fa6c7",
          "fact:002156.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:4b000dd8c091430c0a2a573ac8bdda26fec3c6c140035bdc78384032856c1855",
          "fact:002185.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:ea55f7b1fcc763bfdbd117953819fe0559c278106c80c6862813641d9b46fdc2",
          "fact:002837.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:d0be882b4fb51070a96a82aa2026a6507b7ed70cf2c031b92df023d8cbeebb81",
          "fact:159516.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:2f73b91b66198bd459ee66be11dc1a4a851c2444a0860dea238a5871df3bebd3",
          "fact:159652.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:660c4c4ed8c7bb3230382c3f4e2d245a2b31d74eac01eeaea74beb8e20c7cfe1",
          "fact:600183.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:cb30286be1d6235fde52c38262e835d553e638314d8a37ad914216ebcdc3ed98",
          "fact:600584.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:3935c57e3acc24227ccc4a9fb9ed2bca12ad33bfc141890900bf6e2e7294c953",
          "fact:601899.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:fc6a59785c409fa7087fe8965351b5dfb0917ff8e024acb0899074fc093ec773",
          "fact:885530.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6be020edcc49849787a5bafa5bdc6538b1383503a898cd9be09aa0dd877637b",
          "fact:885552.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:762ce03c7d686b1b9df9190c94169ddbf2c44c70a8c4820cf1e118fa71c58ab2",
          "fact:885756.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6d6cf618dad5fa7fc6ca069f93181ea104abb8f90384ed9e5aa066f196a7fae",
          "fact:886044.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:484c097713e0587beef5f409b9fadc7848d2fd6445871b6c0a6d141bfd3b10f4",
          "fact-input-manifest:sha256:cfc88e6e30938e18395934af6981c374c75b21bdf1ce06baea8ca1bce47010e9"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-21:close",
        "last_success_at": "2026-09-21T07:33:29.530472+00:00",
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
    "role": "trading",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:002156.SZ:2026-09-21"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 56.78,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 59.9,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "strategy_id": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 59.9
  },
  {
    "candidate_id": "002185.SZ:2026-09-21:watch_or_reject",
    "classification": "watch_only",
    "code": "002185.SZ",
    "current_price": 18.55,
    "evidence_refs": [
      "fact:002185.SZ:2026-09-21"
    ],
    "invalidation_price": 15.57,
    "name": "002185.SZ",
    "reason_codes": [
      "price_extended_no_chase"
    ],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:002185.SZ:2026-09-21"
      ],
      "generated_at": "2026-09-21T07:59:22.171923+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-21",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-21T07:32:43.947447+00:00",
          "source-history:000426.SZ:hithink:2026-09-21T07:33:01.888443+00:00",
          "source-history:000603.SZ:hithink:2026-09-21T07:32:59.163757+00:00",
          "source-history:002156.SZ:hithink:2026-09-21T07:33:17.798463+00:00",
          "source-history:002185.SZ:hithink:2026-09-21T07:33:08.064231+00:00",
          "source-history:002837.SZ:hithink:2026-09-21T07:33:20.041145+00:00",
          "source-history:159516.SZ:hithink:2026-09-21T07:32:54.470554+00:00",
          "source-history:159652.SZ:hithink:2026-09-21T07:32:52.111187+00:00",
          "source-history:600183.SH:hithink:2026-09-21T07:33:13.459028+00:00",
          "source-history:600584.SH:hithink:2026-09-21T07:33:15.553124+00:00",
          "source-history:601899.SH:hithink:2026-09-21T07:33:04.285182+00:00",
          "source-history:885530.TI:hithink:2026-09-21T07:33:21.260029+00:00",
          "source-history:885552.TI:hithink:2026-09-21T07:33:22.522332+00:00",
          "source-history:885756.TI:hithink:2026-09-21T07:33:24.936674+00:00",
          "source-history:886044.TI:hithink:2026-09-21T07:33:29.530472+00:00",
          "universe-manifest:sha256:9fd027d4bed04b326c29b07283d46a362264d02388216d01f92dd49a83683f30",
          "fact:000001.SH:hithink:daily_history:2026-09-21:none",
          "raw:sha256:175adb3a2c2e317e9fd6b3ea069da70b1d808e8a835f62cb4f15c554c1cf0dba",
          "fact:000426.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:51c35d1aa7d186148a4a56a257af5f386e8b308c8b2aaf3e0e687dec7d46e042",
          "fact:000603.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:b1b64509b13be630f7d3801e9873e12e74ac7e75eb49fce9145452b41c7fa6c7",
          "fact:002156.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:4b000dd8c091430c0a2a573ac8bdda26fec3c6c140035bdc78384032856c1855",
          "fact:002185.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:ea55f7b1fcc763bfdbd117953819fe0559c278106c80c6862813641d9b46fdc2",
          "fact:002837.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:d0be882b4fb51070a96a82aa2026a6507b7ed70cf2c031b92df023d8cbeebb81",
          "fact:159516.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:2f73b91b66198bd459ee66be11dc1a4a851c2444a0860dea238a5871df3bebd3",
          "fact:159652.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:660c4c4ed8c7bb3230382c3f4e2d245a2b31d74eac01eeaea74beb8e20c7cfe1",
          "fact:600183.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:cb30286be1d6235fde52c38262e835d553e638314d8a37ad914216ebcdc3ed98",
          "fact:600584.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:3935c57e3acc24227ccc4a9fb9ed2bca12ad33bfc141890900bf6e2e7294c953",
          "fact:601899.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:fc6a59785c409fa7087fe8965351b5dfb0917ff8e024acb0899074fc093ec773",
          "fact:885530.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6be020edcc49849787a5bafa5bdc6538b1383503a898cd9be09aa0dd877637b",
          "fact:885552.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:762ce03c7d686b1b9df9190c94169ddbf2c44c70a8c4820cf1e118fa71c58ab2",
          "fact:885756.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6d6cf618dad5fa7fc6ca069f93181ea104abb8f90384ed9e5aa066f196a7fae",
          "fact:886044.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:484c097713e0587beef5f409b9fadc7848d2fd6445871b6c0a6d141bfd3b10f4",
          "fact-input-manifest:sha256:cfc88e6e30938e18395934af6981c374c75b21bdf1ce06baea8ca1bce47010e9"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-21:close",
        "last_success_at": "2026-09-21T07:33:29.530472+00:00",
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
    "role": "trading",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:002185.SZ:2026-09-21"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 15.57,
      "no_chase": true,
      "reason_codes": [
        "price_extended_no_chase"
      ],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 17.236,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "strategy_id": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 17.236
  },
  {
    "candidate_id": "002837.SZ:2026-09-21:watch_or_reject",
    "classification": "watch_only",
    "code": "002837.SZ",
    "current_price": 62.23,
    "evidence_refs": [
      "fact:002837.SZ:2026-09-21"
    ],
    "invalidation_price": 59.84,
    "name": "002837.SZ",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:002837.SZ:2026-09-21"
      ],
      "generated_at": "2026-09-21T07:59:22.171923+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-21",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-21T07:32:43.947447+00:00",
          "source-history:000426.SZ:hithink:2026-09-21T07:33:01.888443+00:00",
          "source-history:000603.SZ:hithink:2026-09-21T07:32:59.163757+00:00",
          "source-history:002156.SZ:hithink:2026-09-21T07:33:17.798463+00:00",
          "source-history:002185.SZ:hithink:2026-09-21T07:33:08.064231+00:00",
          "source-history:002837.SZ:hithink:2026-09-21T07:33:20.041145+00:00",
          "source-history:159516.SZ:hithink:2026-09-21T07:32:54.470554+00:00",
          "source-history:159652.SZ:hithink:2026-09-21T07:32:52.111187+00:00",
          "source-history:600183.SH:hithink:2026-09-21T07:33:13.459028+00:00",
          "source-history:600584.SH:hithink:2026-09-21T07:33:15.553124+00:00",
          "source-history:601899.SH:hithink:2026-09-21T07:33:04.285182+00:00",
          "source-history:885530.TI:hithink:2026-09-21T07:33:21.260029+00:00",
          "source-history:885552.TI:hithink:2026-09-21T07:33:22.522332+00:00",
          "source-history:885756.TI:hithink:2026-09-21T07:33:24.936674+00:00",
          "source-history:886044.TI:hithink:2026-09-21T07:33:29.530472+00:00",
          "universe-manifest:sha256:9fd027d4bed04b326c29b07283d46a362264d02388216d01f92dd49a83683f30",
          "fact:000001.SH:hithink:daily_history:2026-09-21:none",
          "raw:sha256:175adb3a2c2e317e9fd6b3ea069da70b1d808e8a835f62cb4f15c554c1cf0dba",
          "fact:000426.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:51c35d1aa7d186148a4a56a257af5f386e8b308c8b2aaf3e0e687dec7d46e042",
          "fact:000603.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:b1b64509b13be630f7d3801e9873e12e74ac7e75eb49fce9145452b41c7fa6c7",
          "fact:002156.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:4b000dd8c091430c0a2a573ac8bdda26fec3c6c140035bdc78384032856c1855",
          "fact:002185.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:ea55f7b1fcc763bfdbd117953819fe0559c278106c80c6862813641d9b46fdc2",
          "fact:002837.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:d0be882b4fb51070a96a82aa2026a6507b7ed70cf2c031b92df023d8cbeebb81",
          "fact:159516.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:2f73b91b66198bd459ee66be11dc1a4a851c2444a0860dea238a5871df3bebd3",
          "fact:159652.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:660c4c4ed8c7bb3230382c3f4e2d245a2b31d74eac01eeaea74beb8e20c7cfe1",
          "fact:600183.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:cb30286be1d6235fde52c38262e835d553e638314d8a37ad914216ebcdc3ed98",
          "fact:600584.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:3935c57e3acc24227ccc4a9fb9ed2bca12ad33bfc141890900bf6e2e7294c953",
          "fact:601899.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:fc6a59785c409fa7087fe8965351b5dfb0917ff8e024acb0899074fc093ec773",
          "fact:885530.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6be020edcc49849787a5bafa5bdc6538b1383503a898cd9be09aa0dd877637b",
          "fact:885552.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:762ce03c7d686b1b9df9190c94169ddbf2c44c70a8c4820cf1e118fa71c58ab2",
          "fact:885756.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6d6cf618dad5fa7fc6ca069f93181ea104abb8f90384ed9e5aa066f196a7fae",
          "fact:886044.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:484c097713e0587beef5f409b9fadc7848d2fd6445871b6c0a6d141bfd3b10f4",
          "fact-input-manifest:sha256:cfc88e6e30938e18395934af6981c374c75b21bdf1ce06baea8ca1bce47010e9"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-21:close",
        "last_success_at": "2026-09-21T07:33:29.530472+00:00",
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
    "role": "trading",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:002837.SZ:2026-09-21"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 59.84,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 63.30800000000001,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "strategy_id": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 63.30800000000001
  },
  {
    "candidate_id": "600183.SH:2026-09-21:watch_or_reject",
    "classification": "watch_only",
    "code": "600183.SH",
    "current_price": 146.27,
    "evidence_refs": [
      "fact:600183.SH:2026-09-21"
    ],
    "invalidation_price": 129.0,
    "name": "600183.SH",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:600183.SH:2026-09-21"
      ],
      "generated_at": "2026-09-21T07:59:22.171923+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-21",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-21T07:32:43.947447+00:00",
          "source-history:000426.SZ:hithink:2026-09-21T07:33:01.888443+00:00",
          "source-history:000603.SZ:hithink:2026-09-21T07:32:59.163757+00:00",
          "source-history:002156.SZ:hithink:2026-09-21T07:33:17.798463+00:00",
          "source-history:002185.SZ:hithink:2026-09-21T07:33:08.064231+00:00",
          "source-history:002837.SZ:hithink:2026-09-21T07:33:20.041145+00:00",
          "source-history:159516.SZ:hithink:2026-09-21T07:32:54.470554+00:00",
          "source-history:159652.SZ:hithink:2026-09-21T07:32:52.111187+00:00",
          "source-history:600183.SH:hithink:2026-09-21T07:33:13.459028+00:00",
          "source-history:600584.SH:hithink:2026-09-21T07:33:15.553124+00:00",
          "source-history:601899.SH:hithink:2026-09-21T07:33:04.285182+00:00",
          "source-history:885530.TI:hithink:2026-09-21T07:33:21.260029+00:00",
          "source-history:885552.TI:hithink:2026-09-21T07:33:22.522332+00:00",
          "source-history:885756.TI:hithink:2026-09-21T07:33:24.936674+00:00",
          "source-history:886044.TI:hithink:2026-09-21T07:33:29.530472+00:00",
          "universe-manifest:sha256:9fd027d4bed04b326c29b07283d46a362264d02388216d01f92dd49a83683f30",
          "fact:000001.SH:hithink:daily_history:2026-09-21:none",
          "raw:sha256:175adb3a2c2e317e9fd6b3ea069da70b1d808e8a835f62cb4f15c554c1cf0dba",
          "fact:000426.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:51c35d1aa7d186148a4a56a257af5f386e8b308c8b2aaf3e0e687dec7d46e042",
          "fact:000603.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:b1b64509b13be630f7d3801e9873e12e74ac7e75eb49fce9145452b41c7fa6c7",
          "fact:002156.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:4b000dd8c091430c0a2a573ac8bdda26fec3c6c140035bdc78384032856c1855",
          "fact:002185.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:ea55f7b1fcc763bfdbd117953819fe0559c278106c80c6862813641d9b46fdc2",
          "fact:002837.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:d0be882b4fb51070a96a82aa2026a6507b7ed70cf2c031b92df023d8cbeebb81",
          "fact:159516.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:2f73b91b66198bd459ee66be11dc1a4a851c2444a0860dea238a5871df3bebd3",
          "fact:159652.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:660c4c4ed8c7bb3230382c3f4e2d245a2b31d74eac01eeaea74beb8e20c7cfe1",
          "fact:600183.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:cb30286be1d6235fde52c38262e835d553e638314d8a37ad914216ebcdc3ed98",
          "fact:600584.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:3935c57e3acc24227ccc4a9fb9ed2bca12ad33bfc141890900bf6e2e7294c953",
          "fact:601899.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:fc6a59785c409fa7087fe8965351b5dfb0917ff8e024acb0899074fc093ec773",
          "fact:885530.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6be020edcc49849787a5bafa5bdc6538b1383503a898cd9be09aa0dd877637b",
          "fact:885552.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:762ce03c7d686b1b9df9190c94169ddbf2c44c70a8c4820cf1e118fa71c58ab2",
          "fact:885756.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6d6cf618dad5fa7fc6ca069f93181ea104abb8f90384ed9e5aa066f196a7fae",
          "fact:886044.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:484c097713e0587beef5f409b9fadc7848d2fd6445871b6c0a6d141bfd3b10f4",
          "fact-input-manifest:sha256:cfc88e6e30938e18395934af6981c374c75b21bdf1ce06baea8ca1bce47010e9"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-21:close",
        "last_success_at": "2026-09-21T07:33:29.530472+00:00",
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
    "role": "trading",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-21"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 129.0,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 148.192,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "strategy_id": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 148.192
  },
  {
    "candidate_id": "600584.SH:2026-09-21:watch_or_reject",
    "classification": "watch_only",
    "code": "600584.SH",
    "current_price": 72.22,
    "evidence_refs": [
      "fact:600584.SH:2026-09-21"
    ],
    "invalidation_price": 66.33,
    "name": "600584.SH",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:600584.SH:2026-09-21"
      ],
      "generated_at": "2026-09-21T07:59:22.171923+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-21",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-21T07:32:43.947447+00:00",
          "source-history:000426.SZ:hithink:2026-09-21T07:33:01.888443+00:00",
          "source-history:000603.SZ:hithink:2026-09-21T07:32:59.163757+00:00",
          "source-history:002156.SZ:hithink:2026-09-21T07:33:17.798463+00:00",
          "source-history:002185.SZ:hithink:2026-09-21T07:33:08.064231+00:00",
          "source-history:002837.SZ:hithink:2026-09-21T07:33:20.041145+00:00",
          "source-history:159516.SZ:hithink:2026-09-21T07:32:54.470554+00:00",
          "source-history:159652.SZ:hithink:2026-09-21T07:32:52.111187+00:00",
          "source-history:600183.SH:hithink:2026-09-21T07:33:13.459028+00:00",
          "source-history:600584.SH:hithink:2026-09-21T07:33:15.553124+00:00",
          "source-history:601899.SH:hithink:2026-09-21T07:33:04.285182+00:00",
          "source-history:885530.TI:hithink:2026-09-21T07:33:21.260029+00:00",
          "source-history:885552.TI:hithink:2026-09-21T07:33:22.522332+00:00",
          "source-history:885756.TI:hithink:2026-09-21T07:33:24.936674+00:00",
          "source-history:886044.TI:hithink:2026-09-21T07:33:29.530472+00:00",
          "universe-manifest:sha256:9fd027d4bed04b326c29b07283d46a362264d02388216d01f92dd49a83683f30",
          "fact:000001.SH:hithink:daily_history:2026-09-21:none",
          "raw:sha256:175adb3a2c2e317e9fd6b3ea069da70b1d808e8a835f62cb4f15c554c1cf0dba",
          "fact:000426.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:51c35d1aa7d186148a4a56a257af5f386e8b308c8b2aaf3e0e687dec7d46e042",
          "fact:000603.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:b1b64509b13be630f7d3801e9873e12e74ac7e75eb49fce9145452b41c7fa6c7",
          "fact:002156.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:4b000dd8c091430c0a2a573ac8bdda26fec3c6c140035bdc78384032856c1855",
          "fact:002185.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:ea55f7b1fcc763bfdbd117953819fe0559c278106c80c6862813641d9b46fdc2",
          "fact:002837.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:d0be882b4fb51070a96a82aa2026a6507b7ed70cf2c031b92df023d8cbeebb81",
          "fact:159516.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:2f73b91b66198bd459ee66be11dc1a4a851c2444a0860dea238a5871df3bebd3",
          "fact:159652.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:660c4c4ed8c7bb3230382c3f4e2d245a2b31d74eac01eeaea74beb8e20c7cfe1",
          "fact:600183.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:cb30286be1d6235fde52c38262e835d553e638314d8a37ad914216ebcdc3ed98",
          "fact:600584.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:3935c57e3acc24227ccc4a9fb9ed2bca12ad33bfc141890900bf6e2e7294c953",
          "fact:601899.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:fc6a59785c409fa7087fe8965351b5dfb0917ff8e024acb0899074fc093ec773",
          "fact:885530.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6be020edcc49849787a5bafa5bdc6538b1383503a898cd9be09aa0dd877637b",
          "fact:885552.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:762ce03c7d686b1b9df9190c94169ddbf2c44c70a8c4820cf1e118fa71c58ab2",
          "fact:885756.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6d6cf618dad5fa7fc6ca069f93181ea104abb8f90384ed9e5aa066f196a7fae",
          "fact:886044.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:484c097713e0587beef5f409b9fadc7848d2fd6445871b6c0a6d141bfd3b10f4",
          "fact-input-manifest:sha256:cfc88e6e30938e18395934af6981c374c75b21bdf1ce06baea8ca1bce47010e9"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-21:close",
        "last_success_at": "2026-09-21T07:33:29.530472+00:00",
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
    "role": "trading",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:600584.SH:2026-09-21"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 66.33,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 70.79650000000001,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "strategy_id": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 70.79650000000001
  },
  {
    "candidate_id": "601899.SH:2026-09-21:watch_or_reject",
    "classification": "watch_only",
    "code": "601899.SH",
    "current_price": 31.3,
    "evidence_refs": [
      "fact:601899.SH:2026-09-21"
    ],
    "invalidation_price": 30.9,
    "name": "601899.SH",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:601899.SH:2026-09-21"
      ],
      "generated_at": "2026-09-21T07:59:22.171923+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-21",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-21T07:32:43.947447+00:00",
          "source-history:000426.SZ:hithink:2026-09-21T07:33:01.888443+00:00",
          "source-history:000603.SZ:hithink:2026-09-21T07:32:59.163757+00:00",
          "source-history:002156.SZ:hithink:2026-09-21T07:33:17.798463+00:00",
          "source-history:002185.SZ:hithink:2026-09-21T07:33:08.064231+00:00",
          "source-history:002837.SZ:hithink:2026-09-21T07:33:20.041145+00:00",
          "source-history:159516.SZ:hithink:2026-09-21T07:32:54.470554+00:00",
          "source-history:159652.SZ:hithink:2026-09-21T07:32:52.111187+00:00",
          "source-history:600183.SH:hithink:2026-09-21T07:33:13.459028+00:00",
          "source-history:600584.SH:hithink:2026-09-21T07:33:15.553124+00:00",
          "source-history:601899.SH:hithink:2026-09-21T07:33:04.285182+00:00",
          "source-history:885530.TI:hithink:2026-09-21T07:33:21.260029+00:00",
          "source-history:885552.TI:hithink:2026-09-21T07:33:22.522332+00:00",
          "source-history:885756.TI:hithink:2026-09-21T07:33:24.936674+00:00",
          "source-history:886044.TI:hithink:2026-09-21T07:33:29.530472+00:00",
          "universe-manifest:sha256:9fd027d4bed04b326c29b07283d46a362264d02388216d01f92dd49a83683f30",
          "fact:000001.SH:hithink:daily_history:2026-09-21:none",
          "raw:sha256:175adb3a2c2e317e9fd6b3ea069da70b1d808e8a835f62cb4f15c554c1cf0dba",
          "fact:000426.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:51c35d1aa7d186148a4a56a257af5f386e8b308c8b2aaf3e0e687dec7d46e042",
          "fact:000603.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:b1b64509b13be630f7d3801e9873e12e74ac7e75eb49fce9145452b41c7fa6c7",
          "fact:002156.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:4b000dd8c091430c0a2a573ac8bdda26fec3c6c140035bdc78384032856c1855",
          "fact:002185.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:ea55f7b1fcc763bfdbd117953819fe0559c278106c80c6862813641d9b46fdc2",
          "fact:002837.SZ:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:d0be882b4fb51070a96a82aa2026a6507b7ed70cf2c031b92df023d8cbeebb81",
          "fact:159516.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:2f73b91b66198bd459ee66be11dc1a4a851c2444a0860dea238a5871df3bebd3",
          "fact:159652.SZ:hithink:daily_history:2026-09-21:none",
          "raw:sha256:660c4c4ed8c7bb3230382c3f4e2d245a2b31d74eac01eeaea74beb8e20c7cfe1",
          "fact:600183.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:cb30286be1d6235fde52c38262e835d553e638314d8a37ad914216ebcdc3ed98",
          "fact:600584.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:3935c57e3acc24227ccc4a9fb9ed2bca12ad33bfc141890900bf6e2e7294c953",
          "fact:601899.SH:hithink:daily_history:2026-09-21:forward",
          "raw:sha256:fc6a59785c409fa7087fe8965351b5dfb0917ff8e024acb0899074fc093ec773",
          "fact:885530.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6be020edcc49849787a5bafa5bdc6538b1383503a898cd9be09aa0dd877637b",
          "fact:885552.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:762ce03c7d686b1b9df9190c94169ddbf2c44c70a8c4820cf1e118fa71c58ab2",
          "fact:885756.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:e6d6cf618dad5fa7fc6ca069f93181ea104abb8f90384ed9e5aa066f196a7fae",
          "fact:886044.TI:hithink:daily_history:2026-09-21:none",
          "raw:sha256:484c097713e0587beef5f409b9fadc7848d2fd6445871b6c0a6d141bfd3b10f4",
          "fact-input-manifest:sha256:cfc88e6e30938e18395934af6981c374c75b21bdf1ce06baea8ca1bce47010e9"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-21:close",
        "last_success_at": "2026-09-21T07:33:29.530472+00:00",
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
    "role": "trading",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:601899.SH:2026-09-21"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 30.9,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 33.0795,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "strategy_id": "watch_or_reject",
    "structure_rule": "downtrend",
    "structure_stage": "downtrend",
    "structure_transition": "stage_candidate",
    "trigger_price": 33.0795
  }
]
```

## Position Actions

```json
[
  {
    "account_id": null,
    "action_plan_id": "2026-09-21-close-20260921T075922171923Z:000426.SZ:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-21T07:59:22.171923+00:00",
    "candidate_id": "000426.SZ:2026-09-21:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 34.93,
    "data_date": "2026-09-21",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:000426.SZ:2026-09-21"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-21T07:59:22.171923+00:00",
    "invalidation": 34.58,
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
    "setup_type": "watch_or_reject",
    "source": "v2_risk_conflict_pipeline",
    "structure_stage": "downtrend"
  },
  {
    "account_id": null,
    "action_plan_id": "2026-09-21-close-20260921T075922171923Z:000603.SZ:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-21T07:59:22.171923+00:00",
    "candidate_id": "000603.SZ:2026-09-21:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 34.18,
    "data_date": "2026-09-21",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:000603.SZ:2026-09-21"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-21T07:59:22.171923+00:00",
    "invalidation": 32.83,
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
    "setup_type": "watch_or_reject",
    "source": "v2_risk_conflict_pipeline",
    "structure_stage": "downtrend"
  },
  {
    "account_id": null,
    "action_plan_id": "2026-09-21-close-20260921T075922171923Z:002156.SZ:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-21T07:59:22.171923+00:00",
    "candidate_id": "002156.SZ:2026-09-21:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 61.18,
    "data_date": "2026-09-21",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:002156.SZ:2026-09-21"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-21T07:59:22.171923+00:00",
    "invalidation": 56.78,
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
    "setup_type": "watch_or_reject",
    "source": "v2_risk_conflict_pipeline",
    "structure_stage": "downtrend"
  },
  {
    "account_id": null,
    "action_plan_id": "2026-09-21-close-20260921T075922171923Z:002185.SZ:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-21T07:59:22.171923+00:00",
    "candidate_id": "002185.SZ:2026-09-21:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 18.55,
    "data_date": "2026-09-21",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:002185.SZ:2026-09-21"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-21T07:59:22.171923+00:00",
    "invalidation": 15.57,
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
    "setup_type": "watch_or_reject",
    "source": "v2_risk_conflict_pipeline",
    "structure_stage": "downtrend"
  },
  {
    "account_id": null,
    "action_plan_id": "2026-09-21-close-20260921T075922171923Z:002837.SZ:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-21T07:59:22.171923+00:00",
    "candidate_id": "002837.SZ:2026-09-21:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 62.23,
    "data_date": "2026-09-21",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:002837.SZ:2026-09-21"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-21T07:59:22.171923+00:00",
    "invalidation": 59.84,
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
    "setup_type": "watch_or_reject",
    "source": "v2_risk_conflict_pipeline",
    "structure_stage": "downtrend"
  },
  {
    "account_id": null,
    "action_plan_id": "2026-09-21-close-20260921T075922171923Z:600183.SH:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-21T07:59:22.171923+00:00",
    "candidate_id": "600183.SH:2026-09-21:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 146.27,
    "data_date": "2026-09-21",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:600183.SH:2026-09-21"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-21T07:59:22.171923+00:00",
    "invalidation": 129.0,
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
    "setup_type": "watch_or_reject",
    "source": "v2_risk_conflict_pipeline",
    "structure_stage": "downtrend"
  },
  {
    "account_id": null,
    "action_plan_id": "2026-09-21-close-20260921T075922171923Z:600584.SH:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-21T07:59:22.171923+00:00",
    "candidate_id": "600584.SH:2026-09-21:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 72.22,
    "data_date": "2026-09-21",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:600584.SH:2026-09-21"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-21T07:59:22.171923+00:00",
    "invalidation": 66.33,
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
    "setup_type": "watch_or_reject",
    "source": "v2_risk_conflict_pipeline",
    "structure_stage": "downtrend"
  },
  {
    "account_id": null,
    "action_plan_id": "2026-09-21-close-20260921T075922171923Z:601899.SH:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-21T07:59:22.171923+00:00",
    "candidate_id": "601899.SH:2026-09-21:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 31.3,
    "data_date": "2026-09-21",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:601899.SH:2026-09-21"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-21T07:59:22.171923+00:00",
    "invalidation": 30.9,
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
    "setup_type": "watch_or_reject",
    "source": "v2_risk_conflict_pipeline",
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
    "object_id": "2026-09-21-close-20260921T075922171923Z:000426.SZ:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-21-close-20260921T075922171923Z:000603.SZ:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-21-close-20260921T075922171923Z:002156.SZ:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-21-close-20260921T075922171923Z:002185.SZ:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-21-close-20260921T075922171923Z:002837.SZ:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-21-close-20260921T075922171923Z:600183.SH:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-21-close-20260921T075922171923Z:600584.SH:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-21-close-20260921T075922171923Z:601899.SH:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  }
]
```

## Source Dates

```json
{
  "facts": "2026-09-21",
  "signal": "2026-09-21"
}
```

## Evidence Refs

```json
[
  "source-history:000001.SH:hithink:2026-09-21T07:32:43.947447+00:00",
  "source-history:000426.SZ:hithink:2026-09-21T07:33:01.888443+00:00",
  "source-history:000603.SZ:hithink:2026-09-21T07:32:59.163757+00:00",
  "source-history:002156.SZ:hithink:2026-09-21T07:33:17.798463+00:00",
  "source-history:002185.SZ:hithink:2026-09-21T07:33:08.064231+00:00",
  "source-history:002837.SZ:hithink:2026-09-21T07:33:20.041145+00:00",
  "source-history:159516.SZ:hithink:2026-09-21T07:32:54.470554+00:00",
  "source-history:159652.SZ:hithink:2026-09-21T07:32:52.111187+00:00",
  "source-history:600183.SH:hithink:2026-09-21T07:33:13.459028+00:00",
  "source-history:600584.SH:hithink:2026-09-21T07:33:15.553124+00:00",
  "source-history:601899.SH:hithink:2026-09-21T07:33:04.285182+00:00",
  "source-history:885530.TI:hithink:2026-09-21T07:33:21.260029+00:00",
  "source-history:885552.TI:hithink:2026-09-21T07:33:22.522332+00:00",
  "source-history:885756.TI:hithink:2026-09-21T07:33:24.936674+00:00",
  "source-history:886044.TI:hithink:2026-09-21T07:33:29.530472+00:00",
  "universe-manifest:sha256:9fd027d4bed04b326c29b07283d46a362264d02388216d01f92dd49a83683f30",
  "fact:000001.SH:hithink:daily_history:2026-09-21:none",
  "raw:sha256:175adb3a2c2e317e9fd6b3ea069da70b1d808e8a835f62cb4f15c554c1cf0dba",
  "fact:000426.SZ:hithink:daily_history:2026-09-21:forward",
  "raw:sha256:51c35d1aa7d186148a4a56a257af5f386e8b308c8b2aaf3e0e687dec7d46e042",
  "fact:000603.SZ:hithink:daily_history:2026-09-21:forward",
  "raw:sha256:b1b64509b13be630f7d3801e9873e12e74ac7e75eb49fce9145452b41c7fa6c7",
  "fact:002156.SZ:hithink:daily_history:2026-09-21:forward",
  "raw:sha256:4b000dd8c091430c0a2a573ac8bdda26fec3c6c140035bdc78384032856c1855",
  "fact:002185.SZ:hithink:daily_history:2026-09-21:forward",
  "raw:sha256:ea55f7b1fcc763bfdbd117953819fe0559c278106c80c6862813641d9b46fdc2",
  "fact:002837.SZ:hithink:daily_history:2026-09-21:forward",
  "raw:sha256:d0be882b4fb51070a96a82aa2026a6507b7ed70cf2c031b92df023d8cbeebb81",
  "fact:159516.SZ:hithink:daily_history:2026-09-21:none",
  "raw:sha256:2f73b91b66198bd459ee66be11dc1a4a851c2444a0860dea238a5871df3bebd3",
  "fact:159652.SZ:hithink:daily_history:2026-09-21:none",
  "raw:sha256:660c4c4ed8c7bb3230382c3f4e2d245a2b31d74eac01eeaea74beb8e20c7cfe1",
  "fact:600183.SH:hithink:daily_history:2026-09-21:forward",
  "raw:sha256:cb30286be1d6235fde52c38262e835d553e638314d8a37ad914216ebcdc3ed98",
  "fact:600584.SH:hithink:daily_history:2026-09-21:forward",
  "raw:sha256:3935c57e3acc24227ccc4a9fb9ed2bca12ad33bfc141890900bf6e2e7294c953",
  "fact:601899.SH:hithink:daily_history:2026-09-21:forward",
  "raw:sha256:fc6a59785c409fa7087fe8965351b5dfb0917ff8e024acb0899074fc093ec773",
  "fact:885530.TI:hithink:daily_history:2026-09-21:none",
  "raw:sha256:e6be020edcc49849787a5bafa5bdc6538b1383503a898cd9be09aa0dd877637b",
  "fact:885552.TI:hithink:daily_history:2026-09-21:none",
  "raw:sha256:762ce03c7d686b1b9df9190c94169ddbf2c44c70a8c4820cf1e118fa71c58ab2",
  "fact:885756.TI:hithink:daily_history:2026-09-21:none",
  "raw:sha256:e6d6cf618dad5fa7fc6ca069f93181ea104abb8f90384ed9e5aa066f196a7fae",
  "fact:886044.TI:hithink:daily_history:2026-09-21:none",
  "raw:sha256:484c097713e0587beef5f409b9fadc7848d2fd6445871b6c0a6d141bfd3b10f4",
  "fact-input-manifest:sha256:cfc88e6e30938e18395934af6981c374c75b21bdf1ce06baea8ca1bce47010e9"
]
```

## Transition History

```json
[
  {
    "at": "2026-09-21T07:59:22.171923+00:00",
    "from": "created",
    "to": "data_checked"
  },
  {
    "at": "2026-09-21T07:59:22.171923+00:00",
    "from": "data_checked",
    "to": "features_ready"
  },
  {
    "at": "2026-09-21T07:59:22.171923+00:00",
    "from": "features_ready",
    "to": "candidates_generated"
  },
  {
    "at": "2026-09-21T07:59:22.171923+00:00",
    "from": "candidates_generated",
    "to": "risk_covered"
  },
  {
    "at": "2026-09-21T07:59:22.171923+00:00",
    "from": "risk_covered",
    "to": "portfolio_resolved"
  },
  {
    "at": "2026-09-21T07:59:22.171923+00:00",
    "from": "portfolio_resolved",
    "to": "plan_published"
  },
  {
    "at": "2026-09-21T07:59:22.171923+00:00",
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