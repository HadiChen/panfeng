# Decision Bundle

## Overview

```json
{
  "input_manifest_hash": "sha256:84b09fd01f853e74b3d581201d502c0cacc6d35eec9fd9d178314d0e022f24a9",
  "lifecycle_scope": null,
  "offline": true,
  "preregistration_artifact": null,
  "report_id": "2026-09-14-intraday-batch4-validation-v4",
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
        "as_of": "2026-09-14T01:47:34.681920+00:00",
        "asset_type": "index",
        "checked_at": "2026-09-14T01:47:34.681920+00:00",
        "close": 3888.11,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "000001.SH:hithink:daily_history:2026-09-11:none",
        "high": 3912.32,
        "low": 3852.03,
        "open": 3910.92,
        "raw_content_hash": "sha256:5aa2dd13a296c9adffff6c430cb2ba03ddfe77fd721d06aaddd3ac35d3f616d9",
        "raw_metadata": {
          "content_hash": "sha256:5aa2dd13a296c9adffff6c430cb2ba03ddfe77fd721d06aaddd3ac35d3f616d9",
          "endpoint": "index.history",
          "request_key": "history:000001.SH:2026-09-09:2026-09-14",
          "requested_at": "2026-09-14T01:47:34.624628+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/f3bf5bacd7d45273-20260914T014734624475Z-2f7ab332a3494aa6a2f53621b5c44cf1.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-14T01:47:34.624628+00:00",
        "source": "hithink",
        "thscode": "000001.SH",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 958186340000.0,
        "volume": 57912315000
      },
      {
        "as_of": "2026-09-14T01:47:47.274602+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-14T01:47:47.274602+00:00",
        "close": 35.97,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "000426.SZ:hithink:daily_history:2026-09-11:forward",
        "high": 36.72,
        "low": 34.81,
        "open": 36.45,
        "raw_content_hash": "sha256:e507f385e5389d66fa2f13c4fcc46282a552ffbadbc5cb336eaa7775e01112dc",
        "raw_metadata": {
          "content_hash": "sha256:e507f385e5389d66fa2f13c4fcc46282a552ffbadbc5cb336eaa7775e01112dc",
          "endpoint": "market.history",
          "request_key": "history:000426.SZ:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:47:47.248654+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/8a6e9f85a64b9b52-20260914T014747248489Z-a1203d05ff5a4312b6af23117332be24.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-14T01:47:47.248654+00:00",
        "source": "hithink",
        "thscode": "000426.SZ",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 3316582779.23,
        "volume": 93438430
      },
      {
        "as_of": "2026-09-14T01:47:45.507708+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-14T01:47:45.507708+00:00",
        "close": 33.61,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "000603.SZ:hithink:daily_history:2026-09-11:forward",
        "high": 33.93,
        "low": 32.01,
        "open": 33.12,
        "raw_content_hash": "sha256:f536d134e20a2c0489c0a74bf05e2401632a43d5a569161cbbd4c04a720c7fdf",
        "raw_metadata": {
          "content_hash": "sha256:f536d134e20a2c0489c0a74bf05e2401632a43d5a569161cbbd4c04a720c7fdf",
          "endpoint": "market.history",
          "request_key": "history:000603.SZ:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:47:45.478346+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/f00e0defa4de0493-20260914T014745478074Z-e45b16587a594e45826e3a33f8c2ee4d.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-14T01:47:45.478346+00:00",
        "source": "hithink",
        "thscode": "000603.SZ",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 1316103085.24,
        "volume": 39944233
      },
      {
        "as_of": "2026-09-14T01:47:59.616041+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-14T01:47:59.616041+00:00",
        "close": 58.0,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002156.SZ:hithink:daily_history:2026-09-11:forward",
        "high": 58.4,
        "low": 56.22,
        "open": 57.01,
        "raw_content_hash": "sha256:411a0fa7dd4ad0f564253aaa5960e01ae24b3e11dee091794ff867b00402f4b2",
        "raw_metadata": {
          "content_hash": "sha256:411a0fa7dd4ad0f564253aaa5960e01ae24b3e11dee091794ff867b00402f4b2",
          "endpoint": "market.history",
          "request_key": "history:002156.SZ:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:47:59.589310+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/430387385f2edbb2-20260914T014759589102Z-9d77b620688144ffbe5f3adf5acda8c2.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-14T01:47:59.589310+00:00",
        "source": "hithink",
        "thscode": "002156.SZ",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 3148497856.72,
        "volume": 55013059
      },
      {
        "as_of": "2026-09-14T01:47:52.637528+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-14T01:47:52.637528+00:00",
        "close": 16.2,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002185.SZ:hithink:daily_history:2026-09-11:forward",
        "high": 16.26,
        "low": 15.6,
        "open": 16.01,
        "raw_content_hash": "sha256:a2194ffd833ea6071264dde135d83b0f7f24dc6d935c3599cc2221fe888e65dd",
        "raw_metadata": {
          "content_hash": "sha256:a2194ffd833ea6071264dde135d83b0f7f24dc6d935c3599cc2221fe888e65dd",
          "endpoint": "market.history",
          "request_key": "history:002185.SZ:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:47:52.613465+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/172f31246be357a5-20260914T014752613309Z-ea11adc5b1b346e2b7f28e0e2a2e6dca.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-14T01:47:52.613465+00:00",
        "source": "hithink",
        "thscode": "002185.SZ",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 3256823405.64,
        "volume": 203894160
      },
      {
        "as_of": "2026-09-14T01:48:02.958643+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-14T01:48:02.958643+00:00",
        "close": 60.55,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002837.SZ:hithink:daily_history:2026-09-11:forward",
        "high": 61.81,
        "low": 59.38,
        "open": 61.08,
        "raw_content_hash": "sha256:8568b0645adfa18f9886dbe6430fd91812c39a2629310192f26c7c17b4bcf8af",
        "raw_metadata": {
          "content_hash": "sha256:8568b0645adfa18f9886dbe6430fd91812c39a2629310192f26c7c17b4bcf8af",
          "endpoint": "market.history",
          "request_key": "history:002837.SZ:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:48:02.931479+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/7070a40d0b862baf-20260914T014802931288Z-3ca7c83ea2a3421ea44a610793c66f89.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-14T01:48:02.931479+00:00",
        "source": "hithink",
        "thscode": "002837.SZ",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 2278621611.81,
        "volume": 37621279
      },
      {
        "as_of": "2026-09-14T01:47:43.594639+00:00",
        "asset_type": "etf",
        "checked_at": "2026-09-14T01:47:43.594639+00:00",
        "close": 0.653,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "159516.SZ:hithink:daily_history:2026-09-11:none",
        "high": 0.657,
        "low": 0.632,
        "open": 0.656,
        "raw_content_hash": "sha256:0541fddec9a52b21f7cb3941e58c617c8c54cbf7779eb62ded10c7f7af0bce8e",
        "raw_metadata": {
          "content_hash": "sha256:0541fddec9a52b21f7cb3941e58c617c8c54cbf7779eb62ded10c7f7af0bce8e",
          "endpoint": "fund.history",
          "request_key": "history:159516.SZ:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:47:43.570231+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/fund.history/41d410deee9e5393-20260914T014743570042Z-9c183eaa13ab4ce5ab7f03a655747b71.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-14T01:47:43.570231+00:00",
        "source": "hithink",
        "thscode": "159516.SZ",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 2766619000.0,
        "volume": 4276900300
      },
      {
        "as_of": "2026-09-14T01:47:41.768195+00:00",
        "asset_type": "etf",
        "checked_at": "2026-09-14T01:47:41.768195+00:00",
        "close": 1.581,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "159652.SZ:hithink:daily_history:2026-09-11:none",
        "high": 1.6,
        "low": 1.544,
        "open": 1.59,
        "raw_content_hash": "sha256:7fdef9aa272d65d803bbb97ed41a2f8054f76ff3558242851d14e9c42e4c9f91",
        "raw_metadata": {
          "content_hash": "sha256:7fdef9aa272d65d803bbb97ed41a2f8054f76ff3558242851d14e9c42e4c9f91",
          "endpoint": "fund.history",
          "request_key": "history:159652.SZ:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:47:41.743578+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/fund.history/3d2d6955a372e260-20260914T014741743421Z-33bd872e097e4ca3a7de45b954edba81.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-14T01:47:41.743578+00:00",
        "source": "hithink",
        "thscode": "159652.SZ",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 184753170.0,
        "volume": 118032600
      },
      {
        "as_of": "2026-09-14T01:47:54.472351+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-14T01:47:54.472351+00:00",
        "close": 148.43,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "600183.SH:hithink:daily_history:2026-09-11:forward",
        "high": 150.3,
        "low": 138.43,
        "open": 143.55,
        "raw_content_hash": "sha256:484e65440027f19aa063ee3c64de1adb9bd3cbe99a79528189982bbf283e755b",
        "raw_metadata": {
          "content_hash": "sha256:484e65440027f19aa063ee3c64de1adb9bd3cbe99a79528189982bbf283e755b",
          "endpoint": "market.history",
          "request_key": "history:600183.SH:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:47:54.446080+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/fe3f47d8c210487f-20260914T014754445908Z-e1367bbd2e6a4e78bea3bfc4a06ed475.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-14T01:47:54.446080+00:00",
        "source": "hithink",
        "thscode": "600183.SH",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 11515917538.99,
        "volume": 79621052
      },
      {
        "as_of": "2026-09-14T01:47:57.769226+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-14T01:47:57.769226+00:00",
        "close": 67.74,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "600584.SH:hithink:daily_history:2026-09-11:forward",
        "high": 68.12,
        "low": 65.5,
        "open": 66.5,
        "raw_content_hash": "sha256:c192775bd62ea5763cbf61739442471976832ef054c9e42712d00921315728dc",
        "raw_metadata": {
          "content_hash": "sha256:c192775bd62ea5763cbf61739442471976832ef054c9e42712d00921315728dc",
          "endpoint": "market.history",
          "request_key": "history:600584.SH:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:47:57.734903+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/5416cbcd1aed24f6-20260914T014757734663Z-7ffccf8236b74f7fb360280bdc62940f.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-14T01:47:57.734903+00:00",
        "source": "hithink",
        "thscode": "600584.SH",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 4446672973.58,
        "volume": 66541365
      },
      {
        "as_of": "2026-09-14T01:47:49.350880+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-14T01:47:49.350880+00:00",
        "close": 32.26,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "601899.SH:hithink:daily_history:2026-09-11:forward",
        "high": 32.68,
        "low": 31.45,
        "open": 32.5,
        "raw_content_hash": "sha256:0c2e0164d6905353952687b11addea146c08cbb718febec61a4c94d0ddf1b273",
        "raw_metadata": {
          "content_hash": "sha256:0c2e0164d6905353952687b11addea146c08cbb718febec61a4c94d0ddf1b273",
          "endpoint": "market.history",
          "request_key": "history:601899.SH:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:47:49.324521+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/7fa4f21c2aced82d-20260914T014749324360Z-5f1e928743a34da5a284739c62509774.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-14T01:47:49.324521+00:00",
        "source": "hithink",
        "thscode": "601899.SH",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 12179963161.03,
        "volume": 379901716
      },
      {
        "as_of": "2026-09-14T01:48:04.656772+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-14T01:48:04.656772+00:00",
        "close": 3676.808,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885530.TI:hithink:daily_history:2026-09-11:none",
        "high": 3723.679,
        "low": 3606.786,
        "open": 3723.344,
        "raw_content_hash": "sha256:88a84433d6a465d249d7118bc02f0b35cf234e95d2210c02bd63c0229aa07226",
        "raw_metadata": {
          "content_hash": "sha256:88a84433d6a465d249d7118bc02f0b35cf234e95d2210c02bd63c0229aa07226",
          "endpoint": "index.history",
          "request_key": "history:885530.TI:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:48:04.634245+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/04f3296657764cbf-20260914T014804634094Z-ba88bbd9fafa410880ad94abbb846674.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-14T01:48:04.634245+00:00",
        "source": "hithink",
        "thscode": "885530.TI",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 81318223000.0,
        "volume": 5253939100
      },
      {
        "as_of": "2026-09-14T01:48:06.891067+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-14T01:48:06.891067+00:00",
        "close": 3414.675,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885552.TI:hithink:daily_history:2026-09-11:none",
        "high": 3455.42,
        "low": 3348.922,
        "open": 3455.42,
        "raw_content_hash": "sha256:b7b9ee80cb39d2327b9d183f15cec7980898c2ca0fc5aa82630e7cae198cfbad",
        "raw_metadata": {
          "content_hash": "sha256:b7b9ee80cb39d2327b9d183f15cec7980898c2ca0fc5aa82630e7cae198cfbad",
          "endpoint": "index.history",
          "request_key": "history:885552.TI:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:48:06.865006+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/6bb4f8146543fa57-20260914T014806864752Z-3a792f6881964d65be1643e828acf3f2.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-14T01:48:06.865006+00:00",
        "source": "hithink",
        "thscode": "885552.TI",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 134208352000.0,
        "volume": 8324179300
      },
      {
        "as_of": "2026-09-14T01:48:08.696589+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-14T01:48:08.696589+00:00",
        "close": 4737.098,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885756.TI:hithink:daily_history:2026-09-11:none",
        "high": 4761.701,
        "low": 4622.452,
        "open": 4756.171,
        "raw_content_hash": "sha256:a83313bf05577353998e70a8362f6c38f0681841b59aaf5c664fb051d83569e5",
        "raw_metadata": {
          "content_hash": "sha256:a83313bf05577353998e70a8362f6c38f0681841b59aaf5c664fb051d83569e5",
          "endpoint": "index.history",
          "request_key": "history:885756.TI:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:48:08.671028+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/91d81fe2a4163dbe-20260914T014808670869Z-464ef5114dbd4430a3a9a190e478f90a.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-14T01:48:08.671028+00:00",
        "source": "hithink",
        "thscode": "885756.TI",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 730443470000.0,
        "volume": 20005568000
      },
      {
        "as_of": "2026-09-14T01:48:12.724271+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-14T01:48:12.724271+00:00",
        "close": 2170.471,
        "data_date": "2026-09-11",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "886044.TI:hithink:daily_history:2026-09-11:none",
        "high": 2184.161,
        "low": 2120.229,
        "open": 2180.763,
        "raw_content_hash": "sha256:b2d775dd3d41c09e7c74bb2878078a7f71032ae5c8051c0631a20ba5aa57df37",
        "raw_metadata": {
          "content_hash": "sha256:b2d775dd3d41c09e7c74bb2878078a7f71032ae5c8051c0631a20ba5aa57df37",
          "endpoint": "index.history",
          "request_key": "history:886044.TI:2025-08-10:2026-09-14",
          "requested_at": "2026-09-14T01:48:12.698217+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/c2f99a9a601378e6-20260914T014812698040Z-0ff72388b18a4ef78ba9ded9696c3670.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-14T01:48:12.698217+00:00",
        "source": "hithink",
        "thscode": "886044.TI",
        "timestamp_ms": 1789056000000,
        "timezone": "Asia/Shanghai",
        "turnover": 221551100000.0,
        "volume": 6432111600
      }
    ],
    "manifest_digest": "sha256:84b09fd01f853e74b3d581201d502c0cacc6d35eec9fd9d178314d0e022f24a9",
    "run_id": "2026-09-14-intraday-batch4-validation-v4",
    "time_context": {
      "as_of": "2026-09-14T10:28:46+08:00",
      "checked_at": "2026-09-14T10:28:46+08:00",
      "session": "intraday",
      "trade_date": "2026-09-14"
    },
    "trade_date": "2026-09-14",
    "universe_digest": "sha256:bd2ca121489769f475a3b3821874f9dd880011f685499d00c741b8006fcc017d"
  },
  "reason_codes": [],
  "source_gates": {
    "v2-point-in-time-source:2026-09-14:intraday": {
      "adjustment_mode": null,
      "data_date": "2026-09-14",
      "error_refs": [],
      "evidence_refs": [
        "source-history:000001.SH:hithink:2026-09-14T01:47:34.681920+00:00",
        "source-history:000426.SZ:hithink:2026-09-14T01:47:47.274602+00:00",
        "source-history:000603.SZ:hithink:2026-09-14T01:47:45.507708+00:00",
        "source-history:002156.SZ:hithink:2026-09-14T01:47:59.616041+00:00",
        "source-history:002185.SZ:hithink:2026-09-14T01:47:52.637528+00:00",
        "source-history:002837.SZ:hithink:2026-09-14T01:48:02.958643+00:00",
        "source-history:159516.SZ:hithink:2026-09-14T01:47:43.594639+00:00",
        "source-history:159652.SZ:hithink:2026-09-14T01:47:41.768195+00:00",
        "source-history:600183.SH:hithink:2026-09-14T01:47:54.472351+00:00",
        "source-history:600584.SH:hithink:2026-09-14T01:47:57.769226+00:00",
        "source-history:601899.SH:hithink:2026-09-14T01:47:49.350880+00:00",
        "source-history:885530.TI:hithink:2026-09-14T01:48:04.656772+00:00",
        "source-history:885552.TI:hithink:2026-09-14T01:48:06.891067+00:00",
        "source-history:885756.TI:hithink:2026-09-14T01:48:08.696589+00:00",
        "source-history:886044.TI:hithink:2026-09-14T01:48:12.724271+00:00",
        "universe-manifest:sha256:bd2ca121489769f475a3b3821874f9dd880011f685499d00c741b8006fcc017d",
        "fact:000001.SH:hithink:daily_history:2026-09-11:none",
        "raw:sha256:5aa2dd13a296c9adffff6c430cb2ba03ddfe77fd721d06aaddd3ac35d3f616d9",
        "fact:000426.SZ:hithink:daily_history:2026-09-11:forward",
        "raw:sha256:e507f385e5389d66fa2f13c4fcc46282a552ffbadbc5cb336eaa7775e01112dc",
        "fact:000603.SZ:hithink:daily_history:2026-09-11:forward",
        "raw:sha256:f536d134e20a2c0489c0a74bf05e2401632a43d5a569161cbbd4c04a720c7fdf",
        "fact:002156.SZ:hithink:daily_history:2026-09-11:forward",
        "raw:sha256:411a0fa7dd4ad0f564253aaa5960e01ae24b3e11dee091794ff867b00402f4b2",
        "fact:002185.SZ:hithink:daily_history:2026-09-11:forward",
        "raw:sha256:a2194ffd833ea6071264dde135d83b0f7f24dc6d935c3599cc2221fe888e65dd",
        "fact:002837.SZ:hithink:daily_history:2026-09-11:forward",
        "raw:sha256:8568b0645adfa18f9886dbe6430fd91812c39a2629310192f26c7c17b4bcf8af",
        "fact:159516.SZ:hithink:daily_history:2026-09-11:none",
        "raw:sha256:0541fddec9a52b21f7cb3941e58c617c8c54cbf7779eb62ded10c7f7af0bce8e",
        "fact:159652.SZ:hithink:daily_history:2026-09-11:none",
        "raw:sha256:7fdef9aa272d65d803bbb97ed41a2f8054f76ff3558242851d14e9c42e4c9f91",
        "fact:600183.SH:hithink:daily_history:2026-09-11:forward",
        "raw:sha256:484e65440027f19aa063ee3c64de1adb9bd3cbe99a79528189982bbf283e755b",
        "fact:600584.SH:hithink:daily_history:2026-09-11:forward",
        "raw:sha256:c192775bd62ea5763cbf61739442471976832ef054c9e42712d00921315728dc",
        "fact:601899.SH:hithink:daily_history:2026-09-11:forward",
        "raw:sha256:0c2e0164d6905353952687b11addea146c08cbb718febec61a4c94d0ddf1b273",
        "fact:885530.TI:hithink:daily_history:2026-09-11:none",
        "raw:sha256:88a84433d6a465d249d7118bc02f0b35cf234e95d2210c02bd63c0229aa07226",
        "fact:885552.TI:hithink:daily_history:2026-09-11:none",
        "raw:sha256:b7b9ee80cb39d2327b9d183f15cec7980898c2ca0fc5aa82630e7cae198cfbad",
        "fact:885756.TI:hithink:daily_history:2026-09-11:none",
        "raw:sha256:a83313bf05577353998e70a8362f6c38f0681841b59aaf5c664fb051d83569e5",
        "fact:886044.TI:hithink:daily_history:2026-09-11:none",
        "raw:sha256:b2d775dd3d41c09e7c74bb2878078a7f71032ae5c8051c0631a20ba5aa57df37",
        "fact-input-manifest:sha256:84b09fd01f853e74b3d581201d502c0cacc6d35eec9fd9d178314d0e022f24a9"
      ],
      "gate_id": "v2-point-in-time-source:2026-09-14:intraday",
      "last_success_at": "2026-09-14T01:48:12.724271+00:00",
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
  "trade_date": "2026-09-14"
}
```

## Sector State

```json
{
  "status": "unknown",
  "trade_date": "2026-09-14"
}
```

## Strategy Candidates

```json
[
  {
    "candidate_id": "000603.SZ:2026-09-14:watch_or_reject",
    "classification": "watch_only",
    "code": "000603.SZ",
    "evidence_refs": [
      "fact:000603.SZ:2026-09-14"
    ],
    "invalidation_price": 31.29,
    "name": "000603.SZ",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:000603.SZ:2026-09-14"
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
      "trigger_price": 35.701,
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
    "trigger_price": 35.701
  },
  {
    "candidate_id": "000426.SZ:2026-09-14:watch_or_reject",
    "classification": "watch_only",
    "code": "000426.SZ",
    "evidence_refs": [
      "fact:000426.SZ:2026-09-14"
    ],
    "invalidation_price": 35.72,
    "name": "000426.SZ",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:000426.SZ:2026-09-14"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 35.72,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 38.839,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "structure_rule": "hard_breakdown",
    "structure_stage": "breakdown",
    "structure_transition": "stage_candidate",
    "trigger_price": 38.839
  },
  {
    "candidate_id": "601899.SH:2026-09-14:watch_or_reject",
    "classification": "watch_only",
    "code": "601899.SH",
    "evidence_refs": [
      "fact:601899.SH:2026-09-14"
    ],
    "invalidation_price": 32.26,
    "name": "601899.SH",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:601899.SH:2026-09-14"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 32.26,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 33.6365,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "structure_rule": "hard_breakdown",
    "structure_stage": "breakdown",
    "structure_transition": "stage_candidate",
    "trigger_price": 33.6365
  },
  {
    "candidate_id": "002185.SZ:2026-09-14:watch_or_reject",
    "classification": "watch_only",
    "code": "002185.SZ",
    "evidence_refs": [
      "fact:002185.SZ:2026-09-14"
    ],
    "invalidation_price": 15.57,
    "name": "002185.SZ",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:002185.SZ:2026-09-14"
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
      "trigger_price": 16.661,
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
    "trigger_price": 16.661
  },
  {
    "candidate_id": "600183.SH:2026-09-14:trend_reclaim_vwap",
    "classification": "watch_only",
    "code": "600183.SH",
    "evidence_refs": [
      "fact:600183.SH:2026-09-14"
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
            "fact:600183.SH:2026-09-14"
          ],
          "name": "trend_structure",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-14"
          ],
          "name": "ma5_and_ma20_turn_up",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-14"
          ],
          "name": "price_at_ma60",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-14"
          ],
          "name": "reclaimed_vwap",
          "reason_code": "condition_unknown:reclaimed_vwap",
          "required": true,
          "state": "unknown"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-14"
          ],
          "name": "intraday_not_making_new_low",
          "reason_code": "condition_unknown:intraday_not_making_new_low",
          "required": true,
          "state": "unknown"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-14"
          ],
          "name": "market_tailwind",
          "reason_code": "condition_failed:market_tailwind",
          "required": true,
          "state": "failed"
        },
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-14"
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
      "trigger_price": 147.026,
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
    "trigger_price": 147.026
  },
  {
    "candidate_id": "600584.SH:2026-09-14:watch_or_reject",
    "classification": "watch_only",
    "code": "600584.SH",
    "evidence_refs": [
      "fact:600584.SH:2026-09-14"
    ],
    "invalidation_price": 66.15,
    "name": "600584.SH",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:600584.SH:2026-09-14"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 66.15,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 73.06899999999999,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "structure_rule": "hard_breakdown",
    "structure_stage": "breakdown",
    "structure_transition": "stage_candidate",
    "trigger_price": 73.06899999999999
  },
  {
    "candidate_id": "002156.SZ:2026-09-14:watch_or_reject",
    "classification": "watch_only",
    "code": "002156.SZ",
    "evidence_refs": [
      "fact:002156.SZ:2026-09-14"
    ],
    "invalidation_price": 56.87,
    "name": "002156.SZ",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:002156.SZ:2026-09-14"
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
      "trigger_price": 61.177,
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
    "trigger_price": 61.177
  },
  {
    "candidate_id": "002837.SZ:2026-09-14:watch_or_reject",
    "classification": "watch_only",
    "code": "002837.SZ",
    "evidence_refs": [
      "fact:002837.SZ:2026-09-14",
      "probe:sha256:de35ec306990d40045778401f8033729cc8468554e6a639d43bd855db5d680b0",
      "raw:sha256:2ec727f82c6be5269b2401a446af8c13efb7a662c0a8957db7bed7f3eaef516e",
      "raw:sha256:f75d02e4df0676ad9bd48b58a884a70d647b2aef344e8e61ec0257708aa74332"
    ],
    "invalidation_price": 52.59,
    "name": "002837.SZ",
    "reason_codes": [],
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:002837.SZ:2026-09-14",
            "probe:sha256:de35ec306990d40045778401f8033729cc8468554e6a639d43bd855db5d680b0",
            "raw:sha256:2ec727f82c6be5269b2401a446af8c13efb7a662c0a8957db7bed7f3eaef516e",
            "raw:sha256:f75d02e4df0676ad9bd48b58a884a70d647b2aef344e8e61ec0257708aa74332"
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
      "trigger_price": 61.43000000000001,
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
    "trigger_price": 61.43000000000001
  }
]
```

## Position Actions

```json
[
  {
    "account_id": null,
    "action_plan_id": "2026-09-14-intraday-batch4-validation-v4:no-action",
    "action_type": "no_action",
    "as_of": "2026-09-14T02:28:46+00:00",
    "candidate_id": null,
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": null,
    "data_date": "2026-09-14",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "source-history:000001.SH:hithink:2026-09-14T01:47:34.681920+00:00",
      "source-history:000426.SZ:hithink:2026-09-14T01:47:47.274602+00:00",
      "source-history:000603.SZ:hithink:2026-09-14T01:47:45.507708+00:00",
      "source-history:002156.SZ:hithink:2026-09-14T01:47:59.616041+00:00",
      "source-history:002185.SZ:hithink:2026-09-14T01:47:52.637528+00:00",
      "source-history:002837.SZ:hithink:2026-09-14T01:48:02.958643+00:00",
      "source-history:159516.SZ:hithink:2026-09-14T01:47:43.594639+00:00",
      "source-history:159652.SZ:hithink:2026-09-14T01:47:41.768195+00:00",
      "source-history:600183.SH:hithink:2026-09-14T01:47:54.472351+00:00",
      "source-history:600584.SH:hithink:2026-09-14T01:47:57.769226+00:00",
      "source-history:601899.SH:hithink:2026-09-14T01:47:49.350880+00:00",
      "source-history:885530.TI:hithink:2026-09-14T01:48:04.656772+00:00",
      "source-history:885552.TI:hithink:2026-09-14T01:48:06.891067+00:00",
      "source-history:885756.TI:hithink:2026-09-14T01:48:08.696589+00:00",
      "source-history:886044.TI:hithink:2026-09-14T01:48:12.724271+00:00",
      "universe-manifest:sha256:bd2ca121489769f475a3b3821874f9dd880011f685499d00c741b8006fcc017d",
      "fact:000001.SH:hithink:daily_history:2026-09-11:none",
      "raw:sha256:5aa2dd13a296c9adffff6c430cb2ba03ddfe77fd721d06aaddd3ac35d3f616d9",
      "fact:000426.SZ:hithink:daily_history:2026-09-11:forward",
      "raw:sha256:e507f385e5389d66fa2f13c4fcc46282a552ffbadbc5cb336eaa7775e01112dc",
      "fact:000603.SZ:hithink:daily_history:2026-09-11:forward",
      "raw:sha256:f536d134e20a2c0489c0a74bf05e2401632a43d5a569161cbbd4c04a720c7fdf",
      "fact:002156.SZ:hithink:daily_history:2026-09-11:forward",
      "raw:sha256:411a0fa7dd4ad0f564253aaa5960e01ae24b3e11dee091794ff867b00402f4b2",
      "fact:002185.SZ:hithink:daily_history:2026-09-11:forward",
      "raw:sha256:a2194ffd833ea6071264dde135d83b0f7f24dc6d935c3599cc2221fe888e65dd",
      "fact:002837.SZ:hithink:daily_history:2026-09-11:forward",
      "raw:sha256:8568b0645adfa18f9886dbe6430fd91812c39a2629310192f26c7c17b4bcf8af",
      "fact:159516.SZ:hithink:daily_history:2026-09-11:none",
      "raw:sha256:0541fddec9a52b21f7cb3941e58c617c8c54cbf7779eb62ded10c7f7af0bce8e",
      "fact:159652.SZ:hithink:daily_history:2026-09-11:none",
      "raw:sha256:7fdef9aa272d65d803bbb97ed41a2f8054f76ff3558242851d14e9c42e4c9f91",
      "fact:600183.SH:hithink:daily_history:2026-09-11:forward",
      "raw:sha256:484e65440027f19aa063ee3c64de1adb9bd3cbe99a79528189982bbf283e755b",
      "fact:600584.SH:hithink:daily_history:2026-09-11:forward",
      "raw:sha256:c192775bd62ea5763cbf61739442471976832ef054c9e42712d00921315728dc",
      "fact:601899.SH:hithink:daily_history:2026-09-11:forward",
      "raw:sha256:0c2e0164d6905353952687b11addea146c08cbb718febec61a4c94d0ddf1b273",
      "fact:885530.TI:hithink:daily_history:2026-09-11:none",
      "raw:sha256:88a84433d6a465d249d7118bc02f0b35cf234e95d2210c02bd63c0229aa07226",
      "fact:885552.TI:hithink:daily_history:2026-09-11:none",
      "raw:sha256:b7b9ee80cb39d2327b9d183f15cec7980898c2ca0fc5aa82630e7cae198cfbad",
      "fact:885756.TI:hithink:daily_history:2026-09-11:none",
      "raw:sha256:a83313bf05577353998e70a8362f6c38f0681841b59aaf5c664fb051d83569e5",
      "fact:886044.TI:hithink:daily_history:2026-09-11:none",
      "raw:sha256:b2d775dd3d41c09e7c74bb2878078a7f71032ae5c8051c0631a20ba5aa57df37",
      "fact-input-manifest:sha256:84b09fd01f853e74b3d581201d502c0cacc6d35eec9fd9d178314d0e022f24a9"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-14T02:28:46+00:00",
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
    "object_id": "2026-09-14-intraday-batch4-validation-v4:no-action",
    "object_type": "action_plan",
    "version": 2
  }
]
```

## Source Dates

```json
{
  "facts": "2026-09-14",
  "signal": "2026-09-14"
}
```

## Evidence Refs

```json
[
  "source-history:000001.SH:hithink:2026-09-14T01:47:34.681920+00:00",
  "source-history:000426.SZ:hithink:2026-09-14T01:47:47.274602+00:00",
  "source-history:000603.SZ:hithink:2026-09-14T01:47:45.507708+00:00",
  "source-history:002156.SZ:hithink:2026-09-14T01:47:59.616041+00:00",
  "source-history:002185.SZ:hithink:2026-09-14T01:47:52.637528+00:00",
  "source-history:002837.SZ:hithink:2026-09-14T01:48:02.958643+00:00",
  "source-history:159516.SZ:hithink:2026-09-14T01:47:43.594639+00:00",
  "source-history:159652.SZ:hithink:2026-09-14T01:47:41.768195+00:00",
  "source-history:600183.SH:hithink:2026-09-14T01:47:54.472351+00:00",
  "source-history:600584.SH:hithink:2026-09-14T01:47:57.769226+00:00",
  "source-history:601899.SH:hithink:2026-09-14T01:47:49.350880+00:00",
  "source-history:885530.TI:hithink:2026-09-14T01:48:04.656772+00:00",
  "source-history:885552.TI:hithink:2026-09-14T01:48:06.891067+00:00",
  "source-history:885756.TI:hithink:2026-09-14T01:48:08.696589+00:00",
  "source-history:886044.TI:hithink:2026-09-14T01:48:12.724271+00:00",
  "universe-manifest:sha256:bd2ca121489769f475a3b3821874f9dd880011f685499d00c741b8006fcc017d",
  "fact:000001.SH:hithink:daily_history:2026-09-11:none",
  "raw:sha256:5aa2dd13a296c9adffff6c430cb2ba03ddfe77fd721d06aaddd3ac35d3f616d9",
  "fact:000426.SZ:hithink:daily_history:2026-09-11:forward",
  "raw:sha256:e507f385e5389d66fa2f13c4fcc46282a552ffbadbc5cb336eaa7775e01112dc",
  "fact:000603.SZ:hithink:daily_history:2026-09-11:forward",
  "raw:sha256:f536d134e20a2c0489c0a74bf05e2401632a43d5a569161cbbd4c04a720c7fdf",
  "fact:002156.SZ:hithink:daily_history:2026-09-11:forward",
  "raw:sha256:411a0fa7dd4ad0f564253aaa5960e01ae24b3e11dee091794ff867b00402f4b2",
  "fact:002185.SZ:hithink:daily_history:2026-09-11:forward",
  "raw:sha256:a2194ffd833ea6071264dde135d83b0f7f24dc6d935c3599cc2221fe888e65dd",
  "fact:002837.SZ:hithink:daily_history:2026-09-11:forward",
  "raw:sha256:8568b0645adfa18f9886dbe6430fd91812c39a2629310192f26c7c17b4bcf8af",
  "fact:159516.SZ:hithink:daily_history:2026-09-11:none",
  "raw:sha256:0541fddec9a52b21f7cb3941e58c617c8c54cbf7779eb62ded10c7f7af0bce8e",
  "fact:159652.SZ:hithink:daily_history:2026-09-11:none",
  "raw:sha256:7fdef9aa272d65d803bbb97ed41a2f8054f76ff3558242851d14e9c42e4c9f91",
  "fact:600183.SH:hithink:daily_history:2026-09-11:forward",
  "raw:sha256:484e65440027f19aa063ee3c64de1adb9bd3cbe99a79528189982bbf283e755b",
  "fact:600584.SH:hithink:daily_history:2026-09-11:forward",
  "raw:sha256:c192775bd62ea5763cbf61739442471976832ef054c9e42712d00921315728dc",
  "fact:601899.SH:hithink:daily_history:2026-09-11:forward",
  "raw:sha256:0c2e0164d6905353952687b11addea146c08cbb718febec61a4c94d0ddf1b273",
  "fact:885530.TI:hithink:daily_history:2026-09-11:none",
  "raw:sha256:88a84433d6a465d249d7118bc02f0b35cf234e95d2210c02bd63c0229aa07226",
  "fact:885552.TI:hithink:daily_history:2026-09-11:none",
  "raw:sha256:b7b9ee80cb39d2327b9d183f15cec7980898c2ca0fc5aa82630e7cae198cfbad",
  "fact:885756.TI:hithink:daily_history:2026-09-11:none",
  "raw:sha256:a83313bf05577353998e70a8362f6c38f0681841b59aaf5c664fb051d83569e5",
  "fact:886044.TI:hithink:daily_history:2026-09-11:none",
  "raw:sha256:b2d775dd3d41c09e7c74bb2878078a7f71032ae5c8051c0631a20ba5aa57df37",
  "fact-input-manifest:sha256:84b09fd01f853e74b3d581201d502c0cacc6d35eec9fd9d178314d0e022f24a9"
]
```

## Transition History

```json
[
  {
    "at": "2026-09-14T02:28:46+00:00",
    "from": "created",
    "to": "data_checked"
  },
  {
    "at": "2026-09-14T02:28:46+00:00",
    "from": "data_checked",
    "to": "features_ready"
  },
  {
    "at": "2026-09-14T02:28:46+00:00",
    "from": "features_ready",
    "to": "candidates_generated"
  },
  {
    "at": "2026-09-14T02:28:46+00:00",
    "from": "candidates_generated",
    "to": "risk_covered"
  },
  {
    "at": "2026-09-14T02:28:46+00:00",
    "from": "risk_covered",
    "to": "portfolio_resolved"
  },
  {
    "at": "2026-09-14T02:28:46+00:00",
    "from": "portfolio_resolved",
    "to": "plan_published"
  },
  {
    "at": "2026-09-14T02:28:46+00:00",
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