# 成文链路矩阵与流式策略

- 日期：2026-08-05
- 状态：已确认（Wave 1c）
- 范围：热点一键全稿 / 写作台 / 异步 topic / 流式

## 1. 四条成文链路

| 链路 | 入口 | 提示词 | 质检 | 自动重写 | 真人感 |
|---|---|---|---|---|---|
| 热点 classic | `POST /api/news|hotspots/.../create-article` `style=classic` | `news_create` 读书人 system + classic user | `assess_source_alignment`，结构不匹配时 **classic_relaxed** | classic 专用 refine/enforce | 强（第一人称 + 一典故） |
| 热点 non-classic | 同上，非 classic | 报告体结构提示 | `assess_source_alignment` **mandatory 报告体** | 逼回「一句话结论/事实层/…」 | 弱，偏报告 |
| 写作台正文 | `POST /api/ai/generate-content` | `unified_ai` 内联 prompt + HUMAN 约束 | `content_quality_service.evaluate`（含 `human_voice`） | `should_refine_for_quality` → 最多 1 次 | 强 |
| 异步 topic | ARQ `generate_article` | `build_topic_article_messages` | `evaluate` | 同上 | 强 |
| **流式** | `/api/ai-stream/...` | 仅 `build_topic_article_messages` | **无 post-evaluate** | **无** | 仅靠提示词 |

证据：

- 流式：`backend/app/api/ai_streaming.py` 引入 `build_topic_article_messages`，无 `evaluate` / `should_refine`。
- 写作台重写：`backend/app/api/unified_ai.py` + `services/topic_article.py`。
- 古典放宽：`backend/app/api/news_create.py` 中 `classic_relaxed`。

## 2. 双标准冲突

`assess_source_alignment` 的 mandatory 仍认：

`一句话结论 / 事实层 / 洞察层 / 行动清单 / 评论区 / 反常识`

这与「日更真人声线 / 古典滤镜」互斥：

- **classic**：已用 `classic_relaxed` 绕过结构硬门，保留字数与小标题底线。
- **non-classic 热点**：仍走报告体——适合「资讯解读」，不适合「博览群书日更」。
- **evaluate + human_voice**：服务写作台与 topic；模板腔、无「我」可 warning/block。

## 3. 流式策略决策（产品拍板）

**选定：方案 B（默认）**

> 流式只靠强提示词一次成文；完读后前端/用户可点「质检」或「一键润色」走非流式 `evaluate + refine`。  
> 不在流式 SSE 结束后静默整篇重写（避免打断打字机体验与双倍费用）。

方案 A（流式结束后自动 refine）保留为可选增强，需单独开关与预算评估后再做。

### 方案 B 落地要求（后续 Wave）

1. 流式结束回调暴露 `quality_report` 入口（可调现有 `/api/articles` 质检或 generate-content refine）。
2. UI：流式完成后若 `human_voice` 低，展示「建议润色」而非静默覆盖。
3. 文档与设置页说明：流式 = 快草稿；润色 = 可发布。

## 4. 覆盖目标（DoD）

- [x] 矩阵成文（本文）
- [x] 流式策略默认 B
- [ ] UI「建议润色」入口（P1）
- [ ] non-classic 是否与日更声线统一的产品决策（可保持双模式）

## 5. 相关代码

| 文件 | 角色 |
|---|---|
| `backend/app/api/news_create.py` | 热点一键全稿 |
| `backend/app/api/unified_ai.py` | 写作台 generate-content + refine |
| `backend/app/api/ai_streaming.py` | 流式，无后置质检 |
| `backend/app/services/tasks/article_tasks.py` | 异步 topic |
| `backend/app/services/topic_article.py` | 提示词 / should_refine / refine messages |
| `backend/app/services/content_quality_service.py` | evaluate + assess_source_alignment |
| `backend/app/services/writing_templates.py` | HUMAN_VOICE_RULES / SELF_TEST |
