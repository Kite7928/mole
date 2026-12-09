# 热点读模型（Canonical Hotspot）

## 背景（F8）

历史上存在双通道：

- `GET /api/hotspots`：Hotspot 表，DB-first（ARQ worker 落库）
- `GET /api/news*`：NewsItem 表，实时/列表/成稿

前端首页走 hotspots，热点页曾走 news，字段与 id 域不一致。

## CanonicalHotspot 字段

| 字段 | 说明 |
|------|------|
| id | 可选；成稿需要稳定 id |
| title / url / source / source_name / summary | 基础展示 |
| heat_score | 跨源 0-100 主排序 |
| heat_raw | 原始热度 |
| rank / category | 可选 |
| published_at / created_at | ISO 字符串 |
| origin | `hotspot_table` \| `news_item` \| `live` |
| stable_key | 去重键 |

实现：`backend/app/schemas/hotspot_canonical.py`

## Primary / 保留端点

### Primary

- `GET /api/hotspots` — 主列表（Canonical envelope：`items/total/limit/source`）
- `GET /api/hotspots/sources` — 热源列表
- `POST /api/hotspots/refresh` — 异步入队刷新（`status=queued`）
- `POST /api/hotspots/{id}/create-article` — 热点 id 域成稿

### 保留（非主列表）

- `GET /api/news/` — 原始新闻列表
- `GET /api/news/sources` / `POST /api/news/refresh`
- `POST /api/news/{id}/create-article`
- 分析类 news 路由

### Deprecated

- `GET /api/news/hotspots` — 文档标记 DEPRECATED，实现暂保留兼容

## 迁移步骤

1. 后端输出 Canonical DTO（W1）
2. 热点页/首页切到 `/api/hotspots`，成稿切到 `/api/hotspots/{id}/create-article`（W2）
3. 删除前端 `newsHotspots` 幽灵常量，补文档与契约测试（W3）

## 前端筛选与 live 兜底

- 平台筛选必须使用 **source id**（如 `weibo`），不要用 sources 接口返回的中文 `name`。
- `GET /api/hotspots?source=weibo&limit=50` 支持服务端按源过滤；前端切换平台时应带 `source` 查询参数，避免只拉 50 条再本地滤导致漏数。
- live 无库 id 的条目仍可展示；`canCreateArticle=false`，一键全稿/稍后写禁用，需刷新入库后再写。

## 非目标

- 不删除 NewsItem 表
- 不删除 news 写/分析能力
- 不引入多租户

## 验证命令

```powershell
Set-Location backend
python -m pytest tests/test_hotspot_canonical.py tests/test_hotspot_canonical_api.py -q

Set-Location ..\frontend
node --test app/hotspots/hotspot-utils.test.mts app/hotspots/hotspot-page-contract.test.mts
```
