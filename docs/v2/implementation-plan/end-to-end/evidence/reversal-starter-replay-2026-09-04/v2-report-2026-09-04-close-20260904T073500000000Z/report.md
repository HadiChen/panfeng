# Decision Bundle

## Overview

```json
{
  "input_manifest_hash": "sha256:18baca3a67ee1b9a805b460dc09569eb7352b86baa2effc324616608e1e6ae70",
  "lifecycle_scope": null,
  "offline": true,
  "preregistration_artifact": null,
  "report_id": "2026-09-04-close-20260904T073500000000Z",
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
        "as_of": "2026-09-04T06:33:47.161654+00:00",
        "asset_type": "index",
        "checked_at": "2026-09-04T06:33:47.161654+00:00",
        "close": 3961.68,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "000001.SH:hithink:daily_history:2026-09-04:none",
        "high": 3961.68,
        "low": 3955.55,
        "open": 3955.55,
        "raw_content_hash": "sha256:e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3",
        "raw_metadata": {
          "content_hash": "sha256:e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3",
          "endpoint": "index.history",
          "request_key": "history:000001.SH:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T01:31:23.505048+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/46897da0939ed0ae-20260904T013123504908Z-dd8ca730e90445be9d7d3aa45727a63e.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-04T01:31:23.505048+00:00",
        "source": "hithink",
        "thscode": "000001.SH",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 28867239000.0,
        "volume": 1744182900
      },
      {
        "as_of": "2026-09-04T06:33:57.953873+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-04T06:33:57.953873+00:00",
        "close": 38.37,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "000426.SZ:hithink:daily_history:2026-09-04:forward",
        "high": 40.06,
        "low": 38.36,
        "open": 40.05,
        "raw_content_hash": "sha256:4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9",
        "raw_metadata": {
          "content_hash": "sha256:4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9",
          "endpoint": "market.history",
          "request_key": "history:000426.SZ:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T06:33:57.931347+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/60e99a3014ebc4c1-20260904T063357931187Z-12050631d5e44cdd83848f42ce02ed44.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-04T06:33:57.931347+00:00",
        "source": "hithink",
        "thscode": "000426.SZ",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 1510213413.24,
        "volume": 38519578
      },
      {
        "as_of": "2026-09-04T06:33:56.408140+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-04T06:33:56.408140+00:00",
        "close": 36.13,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "000603.SZ:hithink:daily_history:2026-09-04:forward",
        "high": 37.74,
        "low": 36.01,
        "open": 37.03,
        "raw_content_hash": "sha256:41d9b73958a9a991b7f4930e590c487ca9907946efc55c352e3e72cb0499b8d9",
        "raw_metadata": {
          "content_hash": "sha256:41d9b73958a9a991b7f4930e590c487ca9907946efc55c352e3e72cb0499b8d9",
          "endpoint": "market.history",
          "request_key": "history:000603.SZ:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T06:33:56.380738+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/0a86c5644e1a6c90-20260904T063356380598Z-e93c74ed4b704108900aeffc1c8c9136.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-04T06:33:56.380738+00:00",
        "source": "hithink",
        "thscode": "000603.SZ",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 1618783008.49,
        "volume": 43987251
      },
      {
        "as_of": "2026-09-04T06:34:09.753506+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-04T06:34:09.753506+00:00",
        "close": 56.52,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002156.SZ:hithink:daily_history:2026-09-04:forward",
        "high": 60.66,
        "low": 56.48,
        "open": 59.97,
        "raw_content_hash": "sha256:431a03cc426374754867c69a1e57b8eb8ed0f8441633aa4946092ca47d2db80d",
        "raw_metadata": {
          "content_hash": "sha256:431a03cc426374754867c69a1e57b8eb8ed0f8441633aa4946092ca47d2db80d",
          "endpoint": "market.history",
          "request_key": "history:002156.SZ:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T06:34:09.732310+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/2c1280c6dd57ef64-20260904T063409732164Z-810fa53c2f0d4c8b917fe9f1f150e875.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-04T06:34:09.732310+00:00",
        "source": "hithink",
        "thscode": "002156.SZ",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 4214768107.16,
        "volume": 72181374
      },
      {
        "as_of": "2026-09-04T06:34:02.504545+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-04T06:34:02.504545+00:00",
        "close": 15.52,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002185.SZ:hithink:daily_history:2026-09-04:forward",
        "high": 16.28,
        "low": 15.51,
        "open": 16.17,
        "raw_content_hash": "sha256:95512596bcf444ad9a75ce2c9e09b51bfdc1967d052cd86ba3a322b7f8e3ffa6",
        "raw_metadata": {
          "content_hash": "sha256:95512596bcf444ad9a75ce2c9e09b51bfdc1967d052cd86ba3a322b7f8e3ffa6",
          "endpoint": "market.history",
          "request_key": "history:002185.SZ:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T06:34:02.445953+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/9393bde013a36df9-20260904T063402445798Z-b7aeef8887044f898c912f5848668d31.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-04T06:34:02.445953+00:00",
        "source": "hithink",
        "thscode": "002185.SZ",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 2093928731.49,
        "volume": 131466290
      },
      {
        "as_of": "2026-09-04T06:34:15.147542+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-04T06:34:15.147542+00:00",
        "close": 62.88,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "002837.SZ:hithink:daily_history:2026-09-04:forward",
        "high": 67.77,
        "low": 62.86,
        "open": 67.0,
        "raw_content_hash": "sha256:0f1ad5d4f8dfc1b8d65826d07c9e7fcb7971e85639a4b14b201120c737098ea3",
        "raw_metadata": {
          "content_hash": "sha256:0f1ad5d4f8dfc1b8d65826d07c9e7fcb7971e85639a4b14b201120c737098ea3",
          "endpoint": "market.history",
          "request_key": "history:002837.SZ:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T06:34:15.126045+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/a53a8bd87975ab79-20260904T063415125891Z-1b7128997c454d09a95a9fb09b6df4de.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-04T06:34:15.126045+00:00",
        "source": "hithink",
        "thscode": "002837.SZ",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 4744990010.05,
        "volume": 72784679
      },
      {
        "as_of": "2026-09-04T06:33:54.748534+00:00",
        "asset_type": "etf",
        "checked_at": "2026-09-04T06:33:54.748534+00:00",
        "close": 0.652,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "159516.SZ:hithink:daily_history:2026-09-04:none",
        "high": 0.69,
        "low": 0.652,
        "open": 0.684,
        "raw_content_hash": "sha256:41cb4bacbefe83b600992be6aa4347ae2b1f31f7a1bce2d27eff8352a9b92676",
        "raw_metadata": {
          "content_hash": "sha256:41cb4bacbefe83b600992be6aa4347ae2b1f31f7a1bce2d27eff8352a9b92676",
          "endpoint": "fund.history",
          "request_key": "history:159516.SZ:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T06:33:54.728538+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/fund.history/c1cda96766df600d-20260904T063354728381Z-8921dfb08614466797c94c82b7d3773a.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-04T06:33:54.728538+00:00",
        "source": "hithink",
        "thscode": "159516.SZ",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 2921885800.0,
        "volume": 4376101500
      },
      {
        "as_of": "2026-09-04T06:33:51.757949+00:00",
        "asset_type": "etf",
        "checked_at": "2026-09-04T06:33:51.757949+00:00",
        "close": 1.625,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "159652.SZ:hithink:daily_history:2026-09-04:none",
        "high": 1.679,
        "low": 1.625,
        "open": 1.679,
        "raw_content_hash": "sha256:135ddd23ca38e6261750ef309fb67fbd6c3b88558716b0bff5e392f83c805d43",
        "raw_metadata": {
          "content_hash": "sha256:135ddd23ca38e6261750ef309fb67fbd6c3b88558716b0bff5e392f83c805d43",
          "endpoint": "fund.history",
          "request_key": "history:159652.SZ:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T06:33:51.737786+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/fund.history/9f99af75614d0937-20260904T063351737637Z-d91cd450161343a1ad8df5d9e6e78fed.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-04T06:33:51.737786+00:00",
        "source": "hithink",
        "thscode": "159652.SZ",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 124318748.0,
        "volume": 75329380
      },
      {
        "as_of": "2026-09-04T06:34:03.984203+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-04T06:34:03.984203+00:00",
        "close": 136.43,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "600183.SH:hithink:daily_history:2026-09-04:forward",
        "high": 147.8,
        "low": 136.08,
        "open": 145.2,
        "raw_content_hash": "sha256:fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00",
        "raw_metadata": {
          "content_hash": "sha256:fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00",
          "endpoint": "market.history",
          "request_key": "history:600183.SH:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T06:34:03.961215+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/2b50a217b6d568b8-20260904T063403961069Z-b3225d21baa442c39f501b7faa55d7c2.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-04T06:34:03.961215+00:00",
        "source": "hithink",
        "thscode": "600183.SH",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 7877318914.45,
        "volume": 55697105
      },
      {
        "as_of": "2026-09-04T06:34:06.973986+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-04T06:34:06.973986+00:00",
        "close": 66.89,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "600584.SH:hithink:daily_history:2026-09-04:forward",
        "high": 71.92,
        "low": 66.8,
        "open": 71.39,
        "raw_content_hash": "sha256:621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77",
        "raw_metadata": {
          "content_hash": "sha256:621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77",
          "endpoint": "market.history",
          "request_key": "history:600584.SH:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T06:34:06.951862+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/ac3c59084c562ce1-20260904T063406951709Z-8da83ca2df2c4e87b4e3fef9d6fcc3bb.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-04T06:34:06.951862+00:00",
        "source": "hithink",
        "thscode": "600584.SH",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 7034771243.18,
        "volume": 101859997
      },
      {
        "as_of": "2026-09-04T06:33:59.264805+00:00",
        "asset_type": "stock",
        "checked_at": "2026-09-04T06:33:59.264805+00:00",
        "close": 33.23,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "forward",
        "fact_key": "601899.SH:hithink:daily_history:2026-09-04:forward",
        "high": 34.05,
        "low": 33.21,
        "open": 33.85,
        "raw_content_hash": "sha256:c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74",
        "raw_metadata": {
          "content_hash": "sha256:c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74",
          "endpoint": "market.history",
          "request_key": "history:601899.SH:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T06:33:59.238218+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/market.history/240f34d1c3c4aefb-20260904T063359238071Z-569cf3a680a4479e8822d2d7f642deb9.json",
        "reason_codes": [],
        "requested_adjust": "forward",
        "requested_at": "2026-09-04T06:33:59.238218+00:00",
        "source": "hithink",
        "thscode": "601899.SH",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 5183804751.15,
        "volume": 154168739
      },
      {
        "as_of": "2026-09-04T06:34:16.062682+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-04T06:34:16.062682+00:00",
        "close": 3862.734,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885530.TI:hithink:daily_history:2026-09-04:none",
        "high": 3869.122,
        "low": 3857.341,
        "open": 3867.882,
        "raw_content_hash": "sha256:c9ad7cb0cbcbb9db6aa188865e1603f564350e748d7a0ac467c9cb165de4b221",
        "raw_metadata": {
          "content_hash": "sha256:c9ad7cb0cbcbb9db6aa188865e1603f564350e748d7a0ac467c9cb165de4b221",
          "endpoint": "index.history",
          "request_key": "history:885530.TI:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T01:31:54.164610+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/0f867586c3d5a0cd-20260904T013154164468Z-eef21710af944bfea72ddd4be67a1246.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-04T01:31:54.164610+00:00",
        "source": "hithink",
        "thscode": "885530.TI",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 4370566700.0,
        "volume": 286338830
      },
      {
        "as_of": "2026-09-04T06:34:16.984856+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-04T06:34:16.984856+00:00",
        "close": 3585.486,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885552.TI:hithink:daily_history:2026-09-04:none",
        "high": 3588.67,
        "low": 3582.731,
        "open": 3586.953,
        "raw_content_hash": "sha256:b5edfc4729e1d611873eff8cd88c9af32dd640e5d9eef1d5b41c86ab2d7c7127",
        "raw_metadata": {
          "content_hash": "sha256:b5edfc4729e1d611873eff8cd88c9af32dd640e5d9eef1d5b41c86ab2d7c7127",
          "endpoint": "index.history",
          "request_key": "history:885552.TI:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T01:31:55.506061+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/50886a4e68cbcf8f-20260904T013155505908Z-370305f7d9b64398b3abb10442ee23bb.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-04T01:31:55.506061+00:00",
        "source": "hithink",
        "thscode": "885552.TI",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 5655840300.0,
        "volume": 329399850
      },
      {
        "as_of": "2026-09-04T06:34:17.893274+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-04T06:34:17.893274+00:00",
        "close": 4933.298,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "885756.TI:hithink:daily_history:2026-09-04:none",
        "high": 4933.298,
        "low": 4915.903,
        "open": 4915.911,
        "raw_content_hash": "sha256:0c88715897c97d0dd1ad44c8371d5006f03b8cceccf2e614048b47191527402c",
        "raw_metadata": {
          "content_hash": "sha256:0c88715897c97d0dd1ad44c8371d5006f03b8cceccf2e614048b47191527402c",
          "endpoint": "index.history",
          "request_key": "history:885756.TI:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T01:31:56.962857+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/46f728c7fcbc3a09-20260904T013156962705Z-ffba94599f254a25bc8ee2dc3c108609.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-04T01:31:56.962857+00:00",
        "source": "hithink",
        "thscode": "885756.TI",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 31318523000.0,
        "volume": 890442470
      },
      {
        "as_of": "2026-09-04T06:34:19.918275+00:00",
        "asset_type": "sector_index",
        "checked_at": "2026-09-04T06:34:19.918275+00:00",
        "close": 2304.74,
        "data_date": "2026-09-04",
        "data_kind": "daily_history",
        "effective_adjust": "none",
        "fact_key": "886044.TI:hithink:daily_history:2026-09-04:none",
        "high": 2309.044,
        "low": 2304.74,
        "open": 2305.32,
        "raw_content_hash": "sha256:60642fd1d8ccf220ebc2368a1905602ef342fc56f08beb0e2d62b4aa2249e3f5",
        "raw_metadata": {
          "content_hash": "sha256:60642fd1d8ccf220ebc2368a1905602ef342fc56f08beb0e2d62b4aa2249e3f5",
          "endpoint": "index.history",
          "request_key": "history:886044.TI:2025-07-31:2026-09-04",
          "requested_at": "2026-09-04T01:31:59.590864+00:00",
          "source": "hithink"
        },
        "raw_path": "/Users/huadi/Desktop/panfeng/data/raw/hithink/index.history/592bad72fadd2595-20260904T013159590720Z-8e563d9d8f304866bdbd21b7b09c4a25.json",
        "reason_codes": [],
        "requested_adjust": "none",
        "requested_at": "2026-09-04T01:31:59.590864+00:00",
        "source": "hithink",
        "thscode": "886044.TI",
        "timestamp_ms": 1788451200000,
        "timezone": "Asia/Shanghai",
        "turnover": 13955035000.0,
        "volume": 449077740
      }
    ],
    "manifest_digest": "sha256:18baca3a67ee1b9a805b460dc09569eb7352b86baa2effc324616608e1e6ae70",
    "run_id": "2026-09-04-close-20260904T073500000000Z",
    "time_context": {
      "as_of": "2026-09-04T15:05:00+08:00",
      "checked_at": "2026-09-04T15:35:00+08:00",
      "session": "close",
      "trade_date": "2026-09-04"
    },
    "trade_date": "2026-09-04",
    "universe_digest": "sha256:76ae8a6d240bee6f7e90e86a337a304db1de13869b6d46f82e5247725ee99e8e"
  },
  "reason_codes": [],
  "source_gates": {
    "v2-point-in-time-source:2026-09-04:close": {
      "adjustment_mode": null,
      "data_date": "2026-09-04",
      "error_refs": [],
      "evidence_refs": [
        "source-history:000001.SH:hithink:2026-09-04T06:33:47.161654+00:00",
        "source-history:000426.SZ:hithink:2026-09-04T06:33:57.953873+00:00",
        "source-history:000603.SZ:hithink:2026-09-04T06:33:56.408140+00:00",
        "source-history:002156.SZ:hithink:2026-09-04T06:34:09.753506+00:00",
        "source-history:002185.SZ:hithink:2026-09-04T06:34:02.504545+00:00",
        "source-history:002837.SZ:hithink:2026-09-04T06:34:15.147542+00:00",
        "source-history:159516.SZ:hithink:2026-09-04T06:33:54.748534+00:00",
        "source-history:159652.SZ:hithink:2026-09-04T06:33:51.757949+00:00",
        "source-history:600183.SH:hithink:2026-09-04T06:34:03.984203+00:00",
        "source-history:600584.SH:hithink:2026-09-04T06:34:06.973986+00:00",
        "source-history:601899.SH:hithink:2026-09-04T06:33:59.264805+00:00",
        "source-history:885530.TI:hithink:2026-09-04T06:34:16.062682+00:00",
        "source-history:885552.TI:hithink:2026-09-04T06:34:16.984856+00:00",
        "source-history:885756.TI:hithink:2026-09-04T06:34:17.893274+00:00",
        "source-history:886044.TI:hithink:2026-09-04T06:34:19.918275+00:00",
        "universe-manifest:sha256:76ae8a6d240bee6f7e90e86a337a304db1de13869b6d46f82e5247725ee99e8e",
        "fact:000001.SH:hithink:daily_history:2026-09-04:none",
        "raw:sha256:e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3",
        "fact:000426.SZ:hithink:daily_history:2026-09-04:forward",
        "raw:sha256:4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9",
        "fact:000603.SZ:hithink:daily_history:2026-09-04:forward",
        "raw:sha256:41d9b73958a9a991b7f4930e590c487ca9907946efc55c352e3e72cb0499b8d9",
        "fact:002156.SZ:hithink:daily_history:2026-09-04:forward",
        "raw:sha256:431a03cc426374754867c69a1e57b8eb8ed0f8441633aa4946092ca47d2db80d",
        "fact:002185.SZ:hithink:daily_history:2026-09-04:forward",
        "raw:sha256:95512596bcf444ad9a75ce2c9e09b51bfdc1967d052cd86ba3a322b7f8e3ffa6",
        "fact:002837.SZ:hithink:daily_history:2026-09-04:forward",
        "raw:sha256:0f1ad5d4f8dfc1b8d65826d07c9e7fcb7971e85639a4b14b201120c737098ea3",
        "fact:159516.SZ:hithink:daily_history:2026-09-04:none",
        "raw:sha256:41cb4bacbefe83b600992be6aa4347ae2b1f31f7a1bce2d27eff8352a9b92676",
        "fact:159652.SZ:hithink:daily_history:2026-09-04:none",
        "raw:sha256:135ddd23ca38e6261750ef309fb67fbd6c3b88558716b0bff5e392f83c805d43",
        "fact:600183.SH:hithink:daily_history:2026-09-04:forward",
        "raw:sha256:fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00",
        "fact:600584.SH:hithink:daily_history:2026-09-04:forward",
        "raw:sha256:621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77",
        "fact:601899.SH:hithink:daily_history:2026-09-04:forward",
        "raw:sha256:c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74",
        "fact:885530.TI:hithink:daily_history:2026-09-04:none",
        "raw:sha256:c9ad7cb0cbcbb9db6aa188865e1603f564350e748d7a0ac467c9cb165de4b221",
        "fact:885552.TI:hithink:daily_history:2026-09-04:none",
        "raw:sha256:b5edfc4729e1d611873eff8cd88c9af32dd640e5d9eef1d5b41c86ab2d7c7127",
        "fact:885756.TI:hithink:daily_history:2026-09-04:none",
        "raw:sha256:0c88715897c97d0dd1ad44c8371d5006f03b8cceccf2e614048b47191527402c",
        "fact:886044.TI:hithink:daily_history:2026-09-04:none",
        "raw:sha256:60642fd1d8ccf220ebc2368a1905602ef342fc56f08beb0e2d62b4aa2249e3f5",
        "fact-input-manifest:sha256:18baca3a67ee1b9a805b460dc09569eb7352b86baa2effc324616608e1e6ae70"
      ],
      "gate_id": "v2-point-in-time-source:2026-09-04:close",
      "last_success_at": "2026-09-04T06:34:19.918275+00:00",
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
  "trade_date": "2026-09-04"
}
```

## Sector State

```json
{
  "status": "unknown",
  "trade_date": "2026-09-04"
}
```

## Strategy Candidates

```json
[
  {
    "bearish_divergence": false,
    "candidate_id": "000426.SZ:2026-09-04:watch_or_reject",
    "classification": "watch_only",
    "code": "000426.SZ",
    "current_price": 38.37,
    "evidence_refs": [
      "fact:000426.SZ:2026-09-04"
    ],
    "high_volume_stalling": false,
    "invalidation_price": 35.85,
    "name": "000426.SZ",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:000426.SZ:2026-09-04"
      ],
      "generated_at": "2026-09-04T07:35:00+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-04",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-04T06:33:47.161654+00:00",
          "source-history:000426.SZ:hithink:2026-09-04T06:33:57.953873+00:00",
          "source-history:000603.SZ:hithink:2026-09-04T06:33:56.408140+00:00",
          "source-history:002156.SZ:hithink:2026-09-04T06:34:09.753506+00:00",
          "source-history:002185.SZ:hithink:2026-09-04T06:34:02.504545+00:00",
          "source-history:002837.SZ:hithink:2026-09-04T06:34:15.147542+00:00",
          "source-history:159516.SZ:hithink:2026-09-04T06:33:54.748534+00:00",
          "source-history:159652.SZ:hithink:2026-09-04T06:33:51.757949+00:00",
          "source-history:600183.SH:hithink:2026-09-04T06:34:03.984203+00:00",
          "source-history:600584.SH:hithink:2026-09-04T06:34:06.973986+00:00",
          "source-history:601899.SH:hithink:2026-09-04T06:33:59.264805+00:00",
          "source-history:885530.TI:hithink:2026-09-04T06:34:16.062682+00:00",
          "source-history:885552.TI:hithink:2026-09-04T06:34:16.984856+00:00",
          "source-history:885756.TI:hithink:2026-09-04T06:34:17.893274+00:00",
          "source-history:886044.TI:hithink:2026-09-04T06:34:19.918275+00:00",
          "universe-manifest:sha256:76ae8a6d240bee6f7e90e86a337a304db1de13869b6d46f82e5247725ee99e8e",
          "fact:000001.SH:hithink:daily_history:2026-09-04:none",
          "raw:sha256:e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3",
          "fact:000426.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9",
          "fact:000603.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:41d9b73958a9a991b7f4930e590c487ca9907946efc55c352e3e72cb0499b8d9",
          "fact:002156.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:431a03cc426374754867c69a1e57b8eb8ed0f8441633aa4946092ca47d2db80d",
          "fact:002185.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:95512596bcf444ad9a75ce2c9e09b51bfdc1967d052cd86ba3a322b7f8e3ffa6",
          "fact:002837.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:0f1ad5d4f8dfc1b8d65826d07c9e7fcb7971e85639a4b14b201120c737098ea3",
          "fact:159516.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:41cb4bacbefe83b600992be6aa4347ae2b1f31f7a1bce2d27eff8352a9b92676",
          "fact:159652.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:135ddd23ca38e6261750ef309fb67fbd6c3b88558716b0bff5e392f83c805d43",
          "fact:600183.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00",
          "fact:600584.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77",
          "fact:601899.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74",
          "fact:885530.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:c9ad7cb0cbcbb9db6aa188865e1603f564350e748d7a0ac467c9cb165de4b221",
          "fact:885552.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:b5edfc4729e1d611873eff8cd88c9af32dd640e5d9eef1d5b41c86ab2d7c7127",
          "fact:885756.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:0c88715897c97d0dd1ad44c8371d5006f03b8cceccf2e614048b47191527402c",
          "fact:886044.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:60642fd1d8ccf220ebc2368a1905602ef342fc56f08beb0e2d62b4aa2249e3f5",
          "fact-input-manifest:sha256:18baca3a67ee1b9a805b460dc09569eb7352b86baa2effc324616608e1e6ae70"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-04:close",
        "last_success_at": "2026-09-04T06:34:19.918275+00:00",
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
    "sector_id": "885552.TI",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:000426.SZ:2026-09-04"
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
      "trigger_price": 39.3315,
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
    "trigger_price": 39.3315
  },
  {
    "bearish_divergence": false,
    "candidate_id": "000603.SZ:2026-09-04:watch_or_reject",
    "classification": "watch_only",
    "code": "000603.SZ",
    "current_price": 36.13,
    "evidence_refs": [
      "fact:000603.SZ:2026-09-04"
    ],
    "high_volume_stalling": false,
    "invalidation_price": 31.29,
    "name": "000603.SZ",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:000603.SZ:2026-09-04"
      ],
      "generated_at": "2026-09-04T07:35:00+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-04",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-04T06:33:47.161654+00:00",
          "source-history:000426.SZ:hithink:2026-09-04T06:33:57.953873+00:00",
          "source-history:000603.SZ:hithink:2026-09-04T06:33:56.408140+00:00",
          "source-history:002156.SZ:hithink:2026-09-04T06:34:09.753506+00:00",
          "source-history:002185.SZ:hithink:2026-09-04T06:34:02.504545+00:00",
          "source-history:002837.SZ:hithink:2026-09-04T06:34:15.147542+00:00",
          "source-history:159516.SZ:hithink:2026-09-04T06:33:54.748534+00:00",
          "source-history:159652.SZ:hithink:2026-09-04T06:33:51.757949+00:00",
          "source-history:600183.SH:hithink:2026-09-04T06:34:03.984203+00:00",
          "source-history:600584.SH:hithink:2026-09-04T06:34:06.973986+00:00",
          "source-history:601899.SH:hithink:2026-09-04T06:33:59.264805+00:00",
          "source-history:885530.TI:hithink:2026-09-04T06:34:16.062682+00:00",
          "source-history:885552.TI:hithink:2026-09-04T06:34:16.984856+00:00",
          "source-history:885756.TI:hithink:2026-09-04T06:34:17.893274+00:00",
          "source-history:886044.TI:hithink:2026-09-04T06:34:19.918275+00:00",
          "universe-manifest:sha256:76ae8a6d240bee6f7e90e86a337a304db1de13869b6d46f82e5247725ee99e8e",
          "fact:000001.SH:hithink:daily_history:2026-09-04:none",
          "raw:sha256:e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3",
          "fact:000426.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9",
          "fact:000603.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:41d9b73958a9a991b7f4930e590c487ca9907946efc55c352e3e72cb0499b8d9",
          "fact:002156.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:431a03cc426374754867c69a1e57b8eb8ed0f8441633aa4946092ca47d2db80d",
          "fact:002185.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:95512596bcf444ad9a75ce2c9e09b51bfdc1967d052cd86ba3a322b7f8e3ffa6",
          "fact:002837.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:0f1ad5d4f8dfc1b8d65826d07c9e7fcb7971e85639a4b14b201120c737098ea3",
          "fact:159516.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:41cb4bacbefe83b600992be6aa4347ae2b1f31f7a1bce2d27eff8352a9b92676",
          "fact:159652.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:135ddd23ca38e6261750ef309fb67fbd6c3b88558716b0bff5e392f83c805d43",
          "fact:600183.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00",
          "fact:600584.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77",
          "fact:601899.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74",
          "fact:885530.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:c9ad7cb0cbcbb9db6aa188865e1603f564350e748d7a0ac467c9cb165de4b221",
          "fact:885552.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:b5edfc4729e1d611873eff8cd88c9af32dd640e5d9eef1d5b41c86ab2d7c7127",
          "fact:885756.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:0c88715897c97d0dd1ad44c8371d5006f03b8cceccf2e614048b47191527402c",
          "fact:886044.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:60642fd1d8ccf220ebc2368a1905602ef342fc56f08beb0e2d62b4aa2249e3f5",
          "fact-input-manifest:sha256:18baca3a67ee1b9a805b460dc09569eb7352b86baa2effc324616608e1e6ae70"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-04:close",
        "last_success_at": "2026-09-04T06:34:19.918275+00:00",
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
    "sector_id": "885552.TI",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:000603.SZ:2026-09-04"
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
      "trigger_price": 36.46,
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
    "trigger_price": 36.46
  },
  {
    "bearish_divergence": true,
    "candidate_id": "002156.SZ:2026-09-04:watch_or_reject",
    "classification": "watch_only",
    "code": "002156.SZ",
    "current_price": 56.52,
    "divergence_grade": "early_warning",
    "evidence_refs": [
      "fact:002156.SZ:2026-09-04"
    ],
    "high_volume_stalling": false,
    "invalidation_price": 56.52,
    "name": "002156.SZ",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [
        "momentum"
      ],
      "evidence_refs": [
        "fact:002156.SZ:2026-09-04"
      ],
      "generated_at": "2026-09-04T07:35:00+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "divergence_warning",
      "reason_codes": [
        "bearish_divergence"
      ],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-04",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-04T06:33:47.161654+00:00",
          "source-history:000426.SZ:hithink:2026-09-04T06:33:57.953873+00:00",
          "source-history:000603.SZ:hithink:2026-09-04T06:33:56.408140+00:00",
          "source-history:002156.SZ:hithink:2026-09-04T06:34:09.753506+00:00",
          "source-history:002185.SZ:hithink:2026-09-04T06:34:02.504545+00:00",
          "source-history:002837.SZ:hithink:2026-09-04T06:34:15.147542+00:00",
          "source-history:159516.SZ:hithink:2026-09-04T06:33:54.748534+00:00",
          "source-history:159652.SZ:hithink:2026-09-04T06:33:51.757949+00:00",
          "source-history:600183.SH:hithink:2026-09-04T06:34:03.984203+00:00",
          "source-history:600584.SH:hithink:2026-09-04T06:34:06.973986+00:00",
          "source-history:601899.SH:hithink:2026-09-04T06:33:59.264805+00:00",
          "source-history:885530.TI:hithink:2026-09-04T06:34:16.062682+00:00",
          "source-history:885552.TI:hithink:2026-09-04T06:34:16.984856+00:00",
          "source-history:885756.TI:hithink:2026-09-04T06:34:17.893274+00:00",
          "source-history:886044.TI:hithink:2026-09-04T06:34:19.918275+00:00",
          "universe-manifest:sha256:76ae8a6d240bee6f7e90e86a337a304db1de13869b6d46f82e5247725ee99e8e",
          "fact:000001.SH:hithink:daily_history:2026-09-04:none",
          "raw:sha256:e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3",
          "fact:000426.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9",
          "fact:000603.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:41d9b73958a9a991b7f4930e590c487ca9907946efc55c352e3e72cb0499b8d9",
          "fact:002156.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:431a03cc426374754867c69a1e57b8eb8ed0f8441633aa4946092ca47d2db80d",
          "fact:002185.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:95512596bcf444ad9a75ce2c9e09b51bfdc1967d052cd86ba3a322b7f8e3ffa6",
          "fact:002837.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:0f1ad5d4f8dfc1b8d65826d07c9e7fcb7971e85639a4b14b201120c737098ea3",
          "fact:159516.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:41cb4bacbefe83b600992be6aa4347ae2b1f31f7a1bce2d27eff8352a9b92676",
          "fact:159652.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:135ddd23ca38e6261750ef309fb67fbd6c3b88558716b0bff5e392f83c805d43",
          "fact:600183.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00",
          "fact:600584.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77",
          "fact:601899.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74",
          "fact:885530.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:c9ad7cb0cbcbb9db6aa188865e1603f564350e748d7a0ac467c9cb165de4b221",
          "fact:885552.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:b5edfc4729e1d611873eff8cd88c9af32dd640e5d9eef1d5b41c86ab2d7c7127",
          "fact:885756.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:0c88715897c97d0dd1ad44c8371d5006f03b8cceccf2e614048b47191527402c",
          "fact:886044.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:60642fd1d8ccf220ebc2368a1905602ef342fc56f08beb0e2d62b4aa2249e3f5",
          "fact-input-manifest:sha256:18baca3a67ee1b9a805b460dc09569eb7352b86baa2effc324616608e1e6ae70"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-04:close",
        "last_success_at": "2026-09-04T06:34:19.918275+00:00",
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
    "role": "trading",
    "sector_id": "885756.TI",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:002156.SZ:2026-09-04"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 56.52,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 62.81999999999999,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "strategy_id": "watch_or_reject",
    "structure_rule": "hard_breakdown",
    "structure_stage": "breakdown",
    "structure_transition": "stage_candidate",
    "trigger_price": 62.81999999999999
  },
  {
    "bearish_divergence": false,
    "candidate_id": "002185.SZ:2026-09-04:watch_or_reject",
    "classification": "watch_only",
    "code": "002185.SZ",
    "current_price": 15.52,
    "evidence_refs": [
      "fact:002185.SZ:2026-09-04"
    ],
    "high_volume_stalling": false,
    "invalidation_price": 15.52,
    "name": "002185.SZ",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:002185.SZ:2026-09-04"
      ],
      "generated_at": "2026-09-04T07:35:00+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-04",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-04T06:33:47.161654+00:00",
          "source-history:000426.SZ:hithink:2026-09-04T06:33:57.953873+00:00",
          "source-history:000603.SZ:hithink:2026-09-04T06:33:56.408140+00:00",
          "source-history:002156.SZ:hithink:2026-09-04T06:34:09.753506+00:00",
          "source-history:002185.SZ:hithink:2026-09-04T06:34:02.504545+00:00",
          "source-history:002837.SZ:hithink:2026-09-04T06:34:15.147542+00:00",
          "source-history:159516.SZ:hithink:2026-09-04T06:33:54.748534+00:00",
          "source-history:159652.SZ:hithink:2026-09-04T06:33:51.757949+00:00",
          "source-history:600183.SH:hithink:2026-09-04T06:34:03.984203+00:00",
          "source-history:600584.SH:hithink:2026-09-04T06:34:06.973986+00:00",
          "source-history:601899.SH:hithink:2026-09-04T06:33:59.264805+00:00",
          "source-history:885530.TI:hithink:2026-09-04T06:34:16.062682+00:00",
          "source-history:885552.TI:hithink:2026-09-04T06:34:16.984856+00:00",
          "source-history:885756.TI:hithink:2026-09-04T06:34:17.893274+00:00",
          "source-history:886044.TI:hithink:2026-09-04T06:34:19.918275+00:00",
          "universe-manifest:sha256:76ae8a6d240bee6f7e90e86a337a304db1de13869b6d46f82e5247725ee99e8e",
          "fact:000001.SH:hithink:daily_history:2026-09-04:none",
          "raw:sha256:e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3",
          "fact:000426.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9",
          "fact:000603.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:41d9b73958a9a991b7f4930e590c487ca9907946efc55c352e3e72cb0499b8d9",
          "fact:002156.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:431a03cc426374754867c69a1e57b8eb8ed0f8441633aa4946092ca47d2db80d",
          "fact:002185.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:95512596bcf444ad9a75ce2c9e09b51bfdc1967d052cd86ba3a322b7f8e3ffa6",
          "fact:002837.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:0f1ad5d4f8dfc1b8d65826d07c9e7fcb7971e85639a4b14b201120c737098ea3",
          "fact:159516.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:41cb4bacbefe83b600992be6aa4347ae2b1f31f7a1bce2d27eff8352a9b92676",
          "fact:159652.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:135ddd23ca38e6261750ef309fb67fbd6c3b88558716b0bff5e392f83c805d43",
          "fact:600183.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00",
          "fact:600584.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77",
          "fact:601899.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74",
          "fact:885530.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:c9ad7cb0cbcbb9db6aa188865e1603f564350e748d7a0ac467c9cb165de4b221",
          "fact:885552.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:b5edfc4729e1d611873eff8cd88c9af32dd640e5d9eef1d5b41c86ab2d7c7127",
          "fact:885756.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:0c88715897c97d0dd1ad44c8371d5006f03b8cceccf2e614048b47191527402c",
          "fact:886044.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:60642fd1d8ccf220ebc2368a1905602ef342fc56f08beb0e2d62b4aa2249e3f5",
          "fact-input-manifest:sha256:18baca3a67ee1b9a805b460dc09569eb7352b86baa2effc324616608e1e6ae70"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-04:close",
        "last_success_at": "2026-09-04T06:34:19.918275+00:00",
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
    "sector_id": "885756.TI",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:002185.SZ:2026-09-04"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 15.52,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 17.281,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "strategy_id": "watch_or_reject",
    "structure_rule": "hard_breakdown",
    "structure_stage": "breakdown",
    "structure_transition": "stage_candidate",
    "trigger_price": 17.281
  },
  {
    "bearish_divergence": false,
    "candidate_id": "002837.SZ:2026-09-04:reversal_starter",
    "classification": "starter_only",
    "code": "002837.SZ",
    "current_price": 62.88,
    "evidence_refs": [
      "fact:002837.SZ:2026-09-04"
    ],
    "high_volume_stalling": true,
    "invalidation_price": 52.59,
    "name": "002837.SZ",
    "reason_codes": [],
    "resolved_action_type": "open",
    "resolved_classification": "starter_only",
    "risk_overlay": {
      "action_after": "open",
      "action_before": "open",
      "evidence_families": [
        "volume_price"
      ],
      "evidence_refs": [
        "fact:002837.SZ:2026-09-04"
      ],
      "generated_at": "2026-09-04T07:35:00+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "distribution_warning",
      "reason_codes": [
        "high_volume_stalling"
      ],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-04",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-04T06:33:47.161654+00:00",
          "source-history:000426.SZ:hithink:2026-09-04T06:33:57.953873+00:00",
          "source-history:000603.SZ:hithink:2026-09-04T06:33:56.408140+00:00",
          "source-history:002156.SZ:hithink:2026-09-04T06:34:09.753506+00:00",
          "source-history:002185.SZ:hithink:2026-09-04T06:34:02.504545+00:00",
          "source-history:002837.SZ:hithink:2026-09-04T06:34:15.147542+00:00",
          "source-history:159516.SZ:hithink:2026-09-04T06:33:54.748534+00:00",
          "source-history:159652.SZ:hithink:2026-09-04T06:33:51.757949+00:00",
          "source-history:600183.SH:hithink:2026-09-04T06:34:03.984203+00:00",
          "source-history:600584.SH:hithink:2026-09-04T06:34:06.973986+00:00",
          "source-history:601899.SH:hithink:2026-09-04T06:33:59.264805+00:00",
          "source-history:885530.TI:hithink:2026-09-04T06:34:16.062682+00:00",
          "source-history:885552.TI:hithink:2026-09-04T06:34:16.984856+00:00",
          "source-history:885756.TI:hithink:2026-09-04T06:34:17.893274+00:00",
          "source-history:886044.TI:hithink:2026-09-04T06:34:19.918275+00:00",
          "universe-manifest:sha256:76ae8a6d240bee6f7e90e86a337a304db1de13869b6d46f82e5247725ee99e8e",
          "fact:000001.SH:hithink:daily_history:2026-09-04:none",
          "raw:sha256:e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3",
          "fact:000426.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9",
          "fact:000603.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:41d9b73958a9a991b7f4930e590c487ca9907946efc55c352e3e72cb0499b8d9",
          "fact:002156.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:431a03cc426374754867c69a1e57b8eb8ed0f8441633aa4946092ca47d2db80d",
          "fact:002185.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:95512596bcf444ad9a75ce2c9e09b51bfdc1967d052cd86ba3a322b7f8e3ffa6",
          "fact:002837.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:0f1ad5d4f8dfc1b8d65826d07c9e7fcb7971e85639a4b14b201120c737098ea3",
          "fact:159516.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:41cb4bacbefe83b600992be6aa4347ae2b1f31f7a1bce2d27eff8352a9b92676",
          "fact:159652.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:135ddd23ca38e6261750ef309fb67fbd6c3b88558716b0bff5e392f83c805d43",
          "fact:600183.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00",
          "fact:600584.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77",
          "fact:601899.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74",
          "fact:885530.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:c9ad7cb0cbcbb9db6aa188865e1603f564350e748d7a0ac467c9cb165de4b221",
          "fact:885552.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:b5edfc4729e1d611873eff8cd88c9af32dd640e5d9eef1d5b41c86ab2d7c7127",
          "fact:885756.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:0c88715897c97d0dd1ad44c8371d5006f03b8cceccf2e614048b47191527402c",
          "fact:886044.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:60642fd1d8ccf220ebc2368a1905602ef342fc56f08beb0e2d62b4aa2249e3f5",
          "fact-input-manifest:sha256:18baca3a67ee1b9a805b460dc09569eb7352b86baa2effc324616608e1e6ae70"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-04:close",
        "last_success_at": "2026-09-04T06:34:19.918275+00:00",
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
    "role": "trading",
    "sector_id": "886044.TI",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:002837.SZ:2026-09-04"
          ],
          "name": "stage_is_turn",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:002837.SZ:2026-09-04"
          ],
          "name": "ma60_slope_not_accelerating_down",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:002837.SZ:2026-09-04"
          ],
          "name": "ma20_flat_or_up",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:002837.SZ:2026-09-04"
          ],
          "name": "ma5_turning_up",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:002837.SZ:2026-09-04"
          ],
          "name": "price_in_ma_cluster",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:002837.SZ:2026-09-04"
          ],
          "name": "sector_not_retreat",
          "reason_code": null,
          "required": true,
          "state": "passed"
        },
        {
          "evidence_refs": [
            "fact:002837.SZ:2026-09-04"
          ],
          "name": "intraday_not_making_new_low",
          "reason_code": "condition_unknown:intraday_not_making_new_low",
          "required": false,
          "state": "unknown"
        }
      ],
      "invalidation_price": 52.59,
      "no_chase": false,
      "reason_codes": [],
      "required": [
        "close",
        "ma20",
        "structure_stage",
        "ma5_slope_pct_5d",
        "ma20_slope_pct_5d",
        "ma60_slope_pct_5d",
        "invalidation_price"
      ],
      "setup_type": "reversal_starter",
      "status": "signal",
      "supporting": [
        "relative_strength",
        "new_low_15m",
        "new_low_30m",
        "intraday_vwap"
      ],
      "t1_required": true,
      "trigger_price": 66.342,
      "veto": [
        "risk_veto",
        "sector_retreat",
        "price_below_invalidation"
      ]
    },
    "setup_status": "signal",
    "setup_type": "reversal_starter",
    "strategy_id": "reversal_starter",
    "structure_rule": "prelaunch_turn",
    "structure_stage": "prelaunch_turn",
    "structure_transition": "stage_candidate",
    "trigger_price": 66.342
  },
  {
    "bearish_divergence": false,
    "candidate_id": "600183.SH:2026-09-04:watch_or_reject",
    "classification": "watch_only",
    "code": "600183.SH",
    "current_price": 136.43,
    "evidence_refs": [
      "fact:600183.SH:2026-09-04"
    ],
    "high_volume_stalling": false,
    "invalidation_price": 125.47,
    "name": "600183.SH",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:600183.SH:2026-09-04"
      ],
      "generated_at": "2026-09-04T07:35:00+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-04",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-04T06:33:47.161654+00:00",
          "source-history:000426.SZ:hithink:2026-09-04T06:33:57.953873+00:00",
          "source-history:000603.SZ:hithink:2026-09-04T06:33:56.408140+00:00",
          "source-history:002156.SZ:hithink:2026-09-04T06:34:09.753506+00:00",
          "source-history:002185.SZ:hithink:2026-09-04T06:34:02.504545+00:00",
          "source-history:002837.SZ:hithink:2026-09-04T06:34:15.147542+00:00",
          "source-history:159516.SZ:hithink:2026-09-04T06:33:54.748534+00:00",
          "source-history:159652.SZ:hithink:2026-09-04T06:33:51.757949+00:00",
          "source-history:600183.SH:hithink:2026-09-04T06:34:03.984203+00:00",
          "source-history:600584.SH:hithink:2026-09-04T06:34:06.973986+00:00",
          "source-history:601899.SH:hithink:2026-09-04T06:33:59.264805+00:00",
          "source-history:885530.TI:hithink:2026-09-04T06:34:16.062682+00:00",
          "source-history:885552.TI:hithink:2026-09-04T06:34:16.984856+00:00",
          "source-history:885756.TI:hithink:2026-09-04T06:34:17.893274+00:00",
          "source-history:886044.TI:hithink:2026-09-04T06:34:19.918275+00:00",
          "universe-manifest:sha256:76ae8a6d240bee6f7e90e86a337a304db1de13869b6d46f82e5247725ee99e8e",
          "fact:000001.SH:hithink:daily_history:2026-09-04:none",
          "raw:sha256:e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3",
          "fact:000426.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9",
          "fact:000603.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:41d9b73958a9a991b7f4930e590c487ca9907946efc55c352e3e72cb0499b8d9",
          "fact:002156.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:431a03cc426374754867c69a1e57b8eb8ed0f8441633aa4946092ca47d2db80d",
          "fact:002185.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:95512596bcf444ad9a75ce2c9e09b51bfdc1967d052cd86ba3a322b7f8e3ffa6",
          "fact:002837.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:0f1ad5d4f8dfc1b8d65826d07c9e7fcb7971e85639a4b14b201120c737098ea3",
          "fact:159516.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:41cb4bacbefe83b600992be6aa4347ae2b1f31f7a1bce2d27eff8352a9b92676",
          "fact:159652.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:135ddd23ca38e6261750ef309fb67fbd6c3b88558716b0bff5e392f83c805d43",
          "fact:600183.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00",
          "fact:600584.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77",
          "fact:601899.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74",
          "fact:885530.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:c9ad7cb0cbcbb9db6aa188865e1603f564350e748d7a0ac467c9cb165de4b221",
          "fact:885552.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:b5edfc4729e1d611873eff8cd88c9af32dd640e5d9eef1d5b41c86ab2d7c7127",
          "fact:885756.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:0c88715897c97d0dd1ad44c8371d5006f03b8cceccf2e614048b47191527402c",
          "fact:886044.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:60642fd1d8ccf220ebc2368a1905602ef342fc56f08beb0e2d62b4aa2249e3f5",
          "fact-input-manifest:sha256:18baca3a67ee1b9a805b460dc09569eb7352b86baa2effc324616608e1e6ae70"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-04:close",
        "last_success_at": "2026-09-04T06:34:19.918275+00:00",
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
    "sector_id": "885756.TI",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:600183.SH:2026-09-04"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 125.47,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 144.484,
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
    "trigger_price": 144.484
  },
  {
    "bearish_divergence": false,
    "candidate_id": "600584.SH:2026-09-04:watch_or_reject",
    "classification": "watch_only",
    "code": "600584.SH",
    "current_price": 66.89,
    "evidence_refs": [
      "fact:600584.SH:2026-09-04"
    ],
    "high_volume_stalling": false,
    "invalidation_price": 66.89,
    "name": "600584.SH",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:600584.SH:2026-09-04"
      ],
      "generated_at": "2026-09-04T07:35:00+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-04",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-04T06:33:47.161654+00:00",
          "source-history:000426.SZ:hithink:2026-09-04T06:33:57.953873+00:00",
          "source-history:000603.SZ:hithink:2026-09-04T06:33:56.408140+00:00",
          "source-history:002156.SZ:hithink:2026-09-04T06:34:09.753506+00:00",
          "source-history:002185.SZ:hithink:2026-09-04T06:34:02.504545+00:00",
          "source-history:002837.SZ:hithink:2026-09-04T06:34:15.147542+00:00",
          "source-history:159516.SZ:hithink:2026-09-04T06:33:54.748534+00:00",
          "source-history:159652.SZ:hithink:2026-09-04T06:33:51.757949+00:00",
          "source-history:600183.SH:hithink:2026-09-04T06:34:03.984203+00:00",
          "source-history:600584.SH:hithink:2026-09-04T06:34:06.973986+00:00",
          "source-history:601899.SH:hithink:2026-09-04T06:33:59.264805+00:00",
          "source-history:885530.TI:hithink:2026-09-04T06:34:16.062682+00:00",
          "source-history:885552.TI:hithink:2026-09-04T06:34:16.984856+00:00",
          "source-history:885756.TI:hithink:2026-09-04T06:34:17.893274+00:00",
          "source-history:886044.TI:hithink:2026-09-04T06:34:19.918275+00:00",
          "universe-manifest:sha256:76ae8a6d240bee6f7e90e86a337a304db1de13869b6d46f82e5247725ee99e8e",
          "fact:000001.SH:hithink:daily_history:2026-09-04:none",
          "raw:sha256:e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3",
          "fact:000426.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9",
          "fact:000603.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:41d9b73958a9a991b7f4930e590c487ca9907946efc55c352e3e72cb0499b8d9",
          "fact:002156.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:431a03cc426374754867c69a1e57b8eb8ed0f8441633aa4946092ca47d2db80d",
          "fact:002185.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:95512596bcf444ad9a75ce2c9e09b51bfdc1967d052cd86ba3a322b7f8e3ffa6",
          "fact:002837.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:0f1ad5d4f8dfc1b8d65826d07c9e7fcb7971e85639a4b14b201120c737098ea3",
          "fact:159516.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:41cb4bacbefe83b600992be6aa4347ae2b1f31f7a1bce2d27eff8352a9b92676",
          "fact:159652.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:135ddd23ca38e6261750ef309fb67fbd6c3b88558716b0bff5e392f83c805d43",
          "fact:600183.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00",
          "fact:600584.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77",
          "fact:601899.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74",
          "fact:885530.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:c9ad7cb0cbcbb9db6aa188865e1603f564350e748d7a0ac467c9cb165de4b221",
          "fact:885552.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:b5edfc4729e1d611873eff8cd88c9af32dd640e5d9eef1d5b41c86ab2d7c7127",
          "fact:885756.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:0c88715897c97d0dd1ad44c8371d5006f03b8cceccf2e614048b47191527402c",
          "fact:886044.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:60642fd1d8ccf220ebc2368a1905602ef342fc56f08beb0e2d62b4aa2249e3f5",
          "fact-input-manifest:sha256:18baca3a67ee1b9a805b460dc09569eb7352b86baa2effc324616608e1e6ae70"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-04:close",
        "last_success_at": "2026-09-04T06:34:19.918275+00:00",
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
    "sector_id": "885756.TI",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:600584.SH:2026-09-04"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 66.89,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 76.47049999999999,
      "veto": [
        "source_conflict",
        "missing_core_evidence"
      ]
    },
    "setup_status": "watch",
    "setup_type": "watch_or_reject",
    "strategy_id": "watch_or_reject",
    "structure_rule": "hard_breakdown",
    "structure_stage": "breakdown",
    "structure_transition": "stage_candidate",
    "trigger_price": 76.47049999999999
  },
  {
    "bearish_divergence": false,
    "candidate_id": "601899.SH:2026-09-04:watch_or_reject",
    "classification": "watch_only",
    "code": "601899.SH",
    "current_price": 33.23,
    "evidence_refs": [
      "fact:601899.SH:2026-09-04"
    ],
    "high_volume_stalling": false,
    "invalidation_price": 31.79,
    "name": "601899.SH",
    "reason_codes": [],
    "resolved_action_type": "no_action",
    "resolved_classification": "watch_only",
    "risk_overlay": {
      "action_after": "no_action",
      "action_before": "no_action",
      "evidence_families": [],
      "evidence_refs": [
        "fact:601899.SH:2026-09-04"
      ],
      "generated_at": "2026-09-04T07:35:00+00:00",
      "hard_veto": false,
      "object_type": "risk_overlay",
      "overlay": "none",
      "reason_codes": [],
      "research_only": true,
      "source_gate": {
        "adjustment_mode": null,
        "data_date": "2026-09-04",
        "error_refs": [],
        "evidence_refs": [
          "source-history:000001.SH:hithink:2026-09-04T06:33:47.161654+00:00",
          "source-history:000426.SZ:hithink:2026-09-04T06:33:57.953873+00:00",
          "source-history:000603.SZ:hithink:2026-09-04T06:33:56.408140+00:00",
          "source-history:002156.SZ:hithink:2026-09-04T06:34:09.753506+00:00",
          "source-history:002185.SZ:hithink:2026-09-04T06:34:02.504545+00:00",
          "source-history:002837.SZ:hithink:2026-09-04T06:34:15.147542+00:00",
          "source-history:159516.SZ:hithink:2026-09-04T06:33:54.748534+00:00",
          "source-history:159652.SZ:hithink:2026-09-04T06:33:51.757949+00:00",
          "source-history:600183.SH:hithink:2026-09-04T06:34:03.984203+00:00",
          "source-history:600584.SH:hithink:2026-09-04T06:34:06.973986+00:00",
          "source-history:601899.SH:hithink:2026-09-04T06:33:59.264805+00:00",
          "source-history:885530.TI:hithink:2026-09-04T06:34:16.062682+00:00",
          "source-history:885552.TI:hithink:2026-09-04T06:34:16.984856+00:00",
          "source-history:885756.TI:hithink:2026-09-04T06:34:17.893274+00:00",
          "source-history:886044.TI:hithink:2026-09-04T06:34:19.918275+00:00",
          "universe-manifest:sha256:76ae8a6d240bee6f7e90e86a337a304db1de13869b6d46f82e5247725ee99e8e",
          "fact:000001.SH:hithink:daily_history:2026-09-04:none",
          "raw:sha256:e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3",
          "fact:000426.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9",
          "fact:000603.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:41d9b73958a9a991b7f4930e590c487ca9907946efc55c352e3e72cb0499b8d9",
          "fact:002156.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:431a03cc426374754867c69a1e57b8eb8ed0f8441633aa4946092ca47d2db80d",
          "fact:002185.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:95512596bcf444ad9a75ce2c9e09b51bfdc1967d052cd86ba3a322b7f8e3ffa6",
          "fact:002837.SZ:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:0f1ad5d4f8dfc1b8d65826d07c9e7fcb7971e85639a4b14b201120c737098ea3",
          "fact:159516.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:41cb4bacbefe83b600992be6aa4347ae2b1f31f7a1bce2d27eff8352a9b92676",
          "fact:159652.SZ:hithink:daily_history:2026-09-04:none",
          "raw:sha256:135ddd23ca38e6261750ef309fb67fbd6c3b88558716b0bff5e392f83c805d43",
          "fact:600183.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00",
          "fact:600584.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77",
          "fact:601899.SH:hithink:daily_history:2026-09-04:forward",
          "raw:sha256:c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74",
          "fact:885530.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:c9ad7cb0cbcbb9db6aa188865e1603f564350e748d7a0ac467c9cb165de4b221",
          "fact:885552.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:b5edfc4729e1d611873eff8cd88c9af32dd640e5d9eef1d5b41c86ab2d7c7127",
          "fact:885756.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:0c88715897c97d0dd1ad44c8371d5006f03b8cceccf2e614048b47191527402c",
          "fact:886044.TI:hithink:daily_history:2026-09-04:none",
          "raw:sha256:60642fd1d8ccf220ebc2368a1905602ef342fc56f08beb0e2d62b4aa2249e3f5",
          "fact-input-manifest:sha256:18baca3a67ee1b9a805b460dc09569eb7352b86baa2effc324616608e1e6ae70"
        ],
        "gate_id": "v2-point-in-time-source:2026-09-04:close",
        "last_success_at": "2026-09-04T06:34:19.918275+00:00",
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
    "sector_id": "885530.TI",
    "setup_evaluation": {
      "conditions": [
        {
          "evidence_refs": [
            "fact:601899.SH:2026-09-04"
          ],
          "name": "core_setup_unconfirmed",
          "reason_code": "condition_failed:core_setup_unconfirmed",
          "required": false,
          "state": "failed"
        }
      ],
      "invalidation_price": 31.79,
      "no_chase": false,
      "reason_codes": [],
      "required": [],
      "setup_type": "watch_or_reject",
      "status": "watch",
      "supporting": [],
      "t1_required": false,
      "trigger_price": 33.532,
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
    "trigger_price": 33.532
  }
]
```

## Position Actions

```json
[
  {
    "account_id": null,
    "action_plan_id": "2026-09-04-close-20260904T073500000000Z:000426.SZ:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-04T07:35:00+00:00",
    "candidate_id": "000426.SZ:2026-09-04:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 38.37,
    "data_date": "2026-09-04",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:000426.SZ:2026-09-04"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-04T07:35:00+00:00",
    "invalidation": 35.85,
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
    "action_plan_id": "2026-09-04-close-20260904T073500000000Z:000603.SZ:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-04T07:35:00+00:00",
    "candidate_id": "000603.SZ:2026-09-04:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 36.13,
    "data_date": "2026-09-04",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:000603.SZ:2026-09-04"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-04T07:35:00+00:00",
    "invalidation": 31.29,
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
    "action_plan_id": "2026-09-04-close-20260904T073500000000Z:002156.SZ:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-04T07:35:00+00:00",
    "candidate_id": "002156.SZ:2026-09-04:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 56.52,
    "data_date": "2026-09-04",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:002156.SZ:2026-09-04"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-04T07:35:00+00:00",
    "invalidation": 56.52,
    "is_hard_constraint": false,
    "locked_quantity": 0,
    "no_chase": false,
    "object_type": "action_plan",
    "position_precondition": "flat_or_budget_confirmed",
    "pressure": null,
    "reason_codes": [
      "bearish_divergence"
    ],
    "research_only": true,
    "risk_overlay": "divergence_warning",
    "sellable_quantity": 0,
    "setup_type": "watch_or_reject",
    "source": "v2_risk_conflict_pipeline",
    "structure_stage": "breakdown"
  },
  {
    "account_id": null,
    "action_plan_id": "2026-09-04-close-20260904T073500000000Z:002185.SZ:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-04T07:35:00+00:00",
    "candidate_id": "002185.SZ:2026-09-04:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 15.52,
    "data_date": "2026-09-04",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:002185.SZ:2026-09-04"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-04T07:35:00+00:00",
    "invalidation": 15.52,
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
    "structure_stage": "breakdown"
  },
  {
    "account_id": null,
    "action_plan_id": "2026-09-04-close-20260904T073500000000Z:002837.SZ:risk-resolved",
    "action_type": "open",
    "as_of": "2026-09-04T07:35:00+00:00",
    "candidate_id": "002837.SZ:2026-09-04:reversal_starter",
    "chase_forbidden_above": null,
    "classification": "starter_only",
    "confidence": 1.0,
    "current_price": 62.88,
    "data_date": "2026-09-04",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:002837.SZ:2026-09-04"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-04T07:35:00+00:00",
    "invalidation": 52.59,
    "is_hard_constraint": false,
    "locked_quantity": 0,
    "no_chase": false,
    "object_type": "action_plan",
    "position_precondition": "flat_or_budget_confirmed",
    "pressure": null,
    "reason_codes": [
      "high_volume_stalling",
      "portfolio_resolution_pending",
      "required_action_levels_missing"
    ],
    "research_only": true,
    "risk_overlay": "distribution_warning",
    "sellable_quantity": 0,
    "setup_type": "reversal_starter",
    "source": "v2_risk_conflict_pipeline",
    "structure_stage": "prelaunch_turn"
  },
  {
    "account_id": null,
    "action_plan_id": "2026-09-04-close-20260904T073500000000Z:600183.SH:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-04T07:35:00+00:00",
    "candidate_id": "600183.SH:2026-09-04:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 136.43,
    "data_date": "2026-09-04",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:600183.SH:2026-09-04"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-04T07:35:00+00:00",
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
    "setup_type": "watch_or_reject",
    "source": "v2_risk_conflict_pipeline",
    "structure_stage": "downtrend"
  },
  {
    "account_id": null,
    "action_plan_id": "2026-09-04-close-20260904T073500000000Z:600584.SH:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-04T07:35:00+00:00",
    "candidate_id": "600584.SH:2026-09-04:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 66.89,
    "data_date": "2026-09-04",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:600584.SH:2026-09-04"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-04T07:35:00+00:00",
    "invalidation": 66.89,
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
    "structure_stage": "breakdown"
  },
  {
    "account_id": null,
    "action_plan_id": "2026-09-04-close-20260904T073500000000Z:601899.SH:risk-resolved",
    "action_type": "no_action",
    "as_of": "2026-09-04T07:35:00+00:00",
    "candidate_id": "601899.SH:2026-09-04:watch_or_reject",
    "chase_forbidden_above": null,
    "classification": "watch_only",
    "confidence": 1.0,
    "current_price": 33.23,
    "data_date": "2026-09-04",
    "decision_status": "ready",
    "entry_band": null,
    "evidence_refs": [
      "fact:601899.SH:2026-09-04"
    ],
    "evidence_status": "available",
    "executable": false,
    "generated_at": "2026-09-04T07:35:00+00:00",
    "invalidation": 31.79,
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
  "action_type": "open",
  "entry_band": null,
  "executable": false,
  "reason_codes": [
    "portfolio_resolution_pending"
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
    "object_id": "2026-09-04-close-20260904T073500000000Z:000426.SZ:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-04-close-20260904T073500000000Z:000603.SZ:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-04-close-20260904T073500000000Z:002156.SZ:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-04-close-20260904T073500000000Z:002185.SZ:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-04-close-20260904T073500000000Z:002837.SZ:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-04-close-20260904T073500000000Z:600183.SH:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-04-close-20260904T073500000000Z:600584.SH:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  },
  {
    "object_id": "2026-09-04-close-20260904T073500000000Z:601899.SH:risk-resolved",
    "object_type": "action_plan",
    "version": 2
  }
]
```

## Source Dates

```json
{
  "facts": "2026-09-04",
  "signal": "2026-09-04"
}
```

## Evidence Refs

```json
[
  "source-history:000001.SH:hithink:2026-09-04T06:33:47.161654+00:00",
  "source-history:000426.SZ:hithink:2026-09-04T06:33:57.953873+00:00",
  "source-history:000603.SZ:hithink:2026-09-04T06:33:56.408140+00:00",
  "source-history:002156.SZ:hithink:2026-09-04T06:34:09.753506+00:00",
  "source-history:002185.SZ:hithink:2026-09-04T06:34:02.504545+00:00",
  "source-history:002837.SZ:hithink:2026-09-04T06:34:15.147542+00:00",
  "source-history:159516.SZ:hithink:2026-09-04T06:33:54.748534+00:00",
  "source-history:159652.SZ:hithink:2026-09-04T06:33:51.757949+00:00",
  "source-history:600183.SH:hithink:2026-09-04T06:34:03.984203+00:00",
  "source-history:600584.SH:hithink:2026-09-04T06:34:06.973986+00:00",
  "source-history:601899.SH:hithink:2026-09-04T06:33:59.264805+00:00",
  "source-history:885530.TI:hithink:2026-09-04T06:34:16.062682+00:00",
  "source-history:885552.TI:hithink:2026-09-04T06:34:16.984856+00:00",
  "source-history:885756.TI:hithink:2026-09-04T06:34:17.893274+00:00",
  "source-history:886044.TI:hithink:2026-09-04T06:34:19.918275+00:00",
  "universe-manifest:sha256:76ae8a6d240bee6f7e90e86a337a304db1de13869b6d46f82e5247725ee99e8e",
  "fact:000001.SH:hithink:daily_history:2026-09-04:none",
  "raw:sha256:e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3",
  "fact:000426.SZ:hithink:daily_history:2026-09-04:forward",
  "raw:sha256:4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9",
  "fact:000603.SZ:hithink:daily_history:2026-09-04:forward",
  "raw:sha256:41d9b73958a9a991b7f4930e590c487ca9907946efc55c352e3e72cb0499b8d9",
  "fact:002156.SZ:hithink:daily_history:2026-09-04:forward",
  "raw:sha256:431a03cc426374754867c69a1e57b8eb8ed0f8441633aa4946092ca47d2db80d",
  "fact:002185.SZ:hithink:daily_history:2026-09-04:forward",
  "raw:sha256:95512596bcf444ad9a75ce2c9e09b51bfdc1967d052cd86ba3a322b7f8e3ffa6",
  "fact:002837.SZ:hithink:daily_history:2026-09-04:forward",
  "raw:sha256:0f1ad5d4f8dfc1b8d65826d07c9e7fcb7971e85639a4b14b201120c737098ea3",
  "fact:159516.SZ:hithink:daily_history:2026-09-04:none",
  "raw:sha256:41cb4bacbefe83b600992be6aa4347ae2b1f31f7a1bce2d27eff8352a9b92676",
  "fact:159652.SZ:hithink:daily_history:2026-09-04:none",
  "raw:sha256:135ddd23ca38e6261750ef309fb67fbd6c3b88558716b0bff5e392f83c805d43",
  "fact:600183.SH:hithink:daily_history:2026-09-04:forward",
  "raw:sha256:fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00",
  "fact:600584.SH:hithink:daily_history:2026-09-04:forward",
  "raw:sha256:621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77",
  "fact:601899.SH:hithink:daily_history:2026-09-04:forward",
  "raw:sha256:c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74",
  "fact:885530.TI:hithink:daily_history:2026-09-04:none",
  "raw:sha256:c9ad7cb0cbcbb9db6aa188865e1603f564350e748d7a0ac467c9cb165de4b221",
  "fact:885552.TI:hithink:daily_history:2026-09-04:none",
  "raw:sha256:b5edfc4729e1d611873eff8cd88c9af32dd640e5d9eef1d5b41c86ab2d7c7127",
  "fact:885756.TI:hithink:daily_history:2026-09-04:none",
  "raw:sha256:0c88715897c97d0dd1ad44c8371d5006f03b8cceccf2e614048b47191527402c",
  "fact:886044.TI:hithink:daily_history:2026-09-04:none",
  "raw:sha256:60642fd1d8ccf220ebc2368a1905602ef342fc56f08beb0e2d62b4aa2249e3f5",
  "fact-input-manifest:sha256:18baca3a67ee1b9a805b460dc09569eb7352b86baa2effc324616608e1e6ae70"
]
```

## Transition History

```json
[
  {
    "at": "2026-09-04T15:35:00+08:00",
    "from": "created",
    "to": "data_checked"
  },
  {
    "at": "2026-09-04T15:35:00+08:00",
    "from": "data_checked",
    "to": "features_ready"
  },
  {
    "at": "2026-09-04T15:35:00+08:00",
    "from": "features_ready",
    "to": "candidates_generated"
  },
  {
    "at": "2026-09-04T15:35:00+08:00",
    "from": "candidates_generated",
    "to": "risk_covered"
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