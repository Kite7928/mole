# 当前技术债清单

- 更新日期：2026-08-21
- 范围：全栈（FastAPI 后端 + Next.js 前端）
- 来源：本文前身是 2026-07-20 的《功能架构与实际代码审查报告》。该报告指出的 P0/P1 问题（死代码链、前后端契约断裂、不可达功能页）已全部修复，原文见 git 历史。本文只保留**当前仍然成立**的债务项。

---

## 1. 已完成（原 P0/P1，勿再重复处理）

以下问题已在 2026-07 至 2026-08 间清理完毕：

- 死代码链整体删除：`multiplatform` / `publish` / `publish_queue` / `social_pipeline` / `commercial_growth` 路由及对应 service、`tech_fast_food`、`image_processor`、`tasks/publish_tasks.py`。
- `analytics`、`content_strategy` 路由（路由内直写 SQL）整体移除。
- 2026-09：按需求规格范围外下线 `charts` / `creator` / `templates` 挂载（文件保留只读遗留）；事实源见 `docs/ontology/公众号内容工作台-需求规格说明书-V9.md`。
- 前端死链清理：`multiplatform-publish-dialog.tsx`、`publish-queue` / `topic-ideas` / `series` / `content-calendar` / `analytics` 页面均已删除。

## 2. 未偿债务

### 2.1 巨型文件拆分（P2）

| 文件 | 行数（2026-08-21 实测） | 说明 |
|------|-----:|------|
| `app/api/unified_ai.py` | 1560 | 超 500 行阈值最多 |
| `app/api/wechat.py` | 1333 | 微信主链路，拆分需回归测试护航 |
| `app/api/unified_ai_advanced.py` | 534 | 贴阈值 |

`articles` 已拆为 crud/batch/images/tags/stats 等子文件，可作为拆分范式。

### 2.2 AI 路由碎片化（P2）

`ai`（unified_ai）、`ai/advanced`、`ai-stream`、`ai-enhance` 四个前缀职责边界模糊，另有 `services/unified_ai_service.py`。收敛前先梳理能力划分，避免边拆边长。

### 2.3 模型残留（P2）

| 模型 | 现状 | 建议 |
|------|------|------|
| `models/content_strategy.py` | **真孤儿**：仅 `models/__init__.py` 导出，无任何业务引用（路由已删） | 可直接删除 |
| `models/publish_platform.py` | **非孤儿**：被 `api/articles_stats.py` 的平台统计引用（`PlatformType`/`PublishRecord`/`PublishStatus`），但多平台发布功能本身已下线 | 与「平台分布统计」是否保留一起做产品决策；删除时须连带改 `articles_stats.py` |

注意：早期审查曾把两者都标记为孤儿，`publish_platform` 经核实仍被活代码引用，删除前必须处理引用链。

### 2.4 测试套件红（P2，优先级上调）

2026-08-21 本地实测 `pytest tests/`：**201 passed / 44 failed**（约 254 秒）。

- 失败集中在 wechat 相关异步测试，典型报错为 `coroutine ... was never awaited` 与事件循环 `RuntimeError`，疑似 pytest-asyncio 运行方式或环境问题，也可能是真实回归——**需先定性再修**。
- 原 2026-07-20 报告中的测试债（`test_simple.py` 元测试、`test_image_service.py` 改名引用、`test_api_statistics.py` 路由迁移）对应文件已不在 `tests/`，视为已清理。
- backend 根目录原有的 5 个一次性调试脚本已于 2026-08-21 删除（git 历史可查）。

### 2.5 Pydantic V2 迁移（P3）

仍在使用弃用的 `class Config` 写法（V3 将报错），共 4 处：

- `app/api/news_base.py:39`
- `app/api/rss_sources.py:77`
- `app/api/templates.py:34`
- `app/core/config.py:181`

统一改为 `model_config = ConfigDict(...)`。

### 2.6 安全配置依赖运行时（P3）

会话 Cookie 的 `Secure` 属性不是代码强制：`api/auth.py` 中 `secure = settings.ADMIN_SESSION_SECURE and not settings.DEBUG`。`ADMIN_SESSION_SECURE` 默认 `True`，但若部署方误设 `False` 或忘关 `DEBUG`，生产 Cookie 将不带 `Secure`。可选改进：生产环境（`DEBUG=false`）下拒绝启动或告警。

### 2.7 前端请求未收敛到 `lib/api.ts`（P3，规范 F1/F6）

12 个前端文件共 43 处直接调用 `apiFetch(` 拼 URL，未走 `lib/api.ts` 的端点常量；返回类型也多为无类型 JSON 推断。按 `.trellis/spec/` F1/F6 规范应逐步收敛。

## 3. 处理顺序建议

1. 先定性并修复 2.4 测试红（没有绿测试，后面每一步都裸奔）。
2. 低风险快赢：2.3 删 `content_strategy.py` 孤儿模型、2.5 Pydantic V2 四处替换。
3. 中风险：2.6 生产安全启动检查、2.7 前端请求收敛。
4. 高成本单独规划：2.1 巨型文件拆分、2.2 AI 路由收敛、2.3 `publish_platform` 产品决策。
