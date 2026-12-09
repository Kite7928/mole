# 后端测试失败分类（Wave 1b / 2026-08-05）

## 全量套件 vs 分簇

| 模式 | 结果 | 说明 |
|---|---|---|
| `pytest -q` 全量 | 曾报 46 failed | 含 event_loop 污染、套件间串扰假阳性 |
| 分簇重跑 secret/pollinations/wechat/source/unified | 多数转绿 | **真失败远少于 46** |

## 真失败（已修）

| 用例 | 类型 | 处理 |
|---|---|---|
| `test_migration_bootstrap::...fresh_sqlite` | 契约过期 | `HEAD_REVISION` → `20260727_0010` |
| `test_commercial_growth` 两 API 用例 | 路由下线 | 改为 404 期望 / 指向 `/api/wechat/compliance/check` |
| `test_source_pipeline::rsshub_subscription...` | 契约过期 | 不再硬编码 `rsshub.app`，用 `SourceService.resolve_rss_source_url` |

## 假失败 / 环境

| 现象 | 原因 | 建议 |
|---|---|---|
| `coroutine ... never awaited` 在全量末尾 | 自定义 `event_loop` fixture + 套件污染 | 后续改 `asyncio_mode`/去掉 session 级 loop；分簇跑不受影响 |
| secret_boundaries / pollinations 分簇全绿 | 全量时被污染 | CI 保持分簇或 xdist worker 隔离 |

## commercial_growth 去留（P1-5 决策）

- **保留** `CommercialGrowthService` 评分与合规逻辑（`wechat.check_publish_compliance` 仍用）。
- **删除** 独立 `/api/commercial-growth/*` 路由（已不存在）；测试不再要求该前缀。
- metrics sync job API：**不做**恢复。

## 后续 Wave 2a

- 清掉 `conftest.event_loop` 弃用写法，降低全量假红。
- CI：默认跑 unit；integration 标记外网/ Redis 用例。
