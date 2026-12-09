# 文章配图 API 分工（P0-4）

- 日期：2026-08-05
- 结论：**不是重复实现，是封面 vs 正文批量两条路径**；收敛方式为「文档化 + 命名清晰」，不做强行合并。

## 路径

| 路由挂载 | 文件 | 前端调用 | 职责 |
|---|---|---|---|
| `/api/articles/{id}/images/*` | `api/article_images.py` | `generateArticleImages` → `.../images/generate-batch` | 正文段落配图批量生成/重生成/分析/风格 |
| `/api/articles/...` 子路由 | `api/articles_images.py` via `articles.py` | `.../generate-cover`、`generate-batch-covers` | **仅封面**生成并回写 `cover_image_url` |

`main.py`：

- `article_images.router` → prefix `/api/articles/{article_id}/images`
- `articles.router` → prefix `/api/articles`（内含 covers）

## 为何保留两条

1. 写作台推草稿前「自动补正文配图」走 **images/generate-batch**（`article_image_service`）。
2. 封面单独「生成/重生成」走 **generate-cover**（`image_generation_service`），路径与响应形状不同。
3. 强行合并会破坏现网 URL 与两种 service 边界。

## 后续可选（非本 Wave 必须）

- 将 cover 端点物理挪到 `article_images.py` 并在 `articles.py` 保留兼容 re-export。
- OpenAPI tag 统一为「文章配图」，避免 `articles_images` 文件名误导。

## 验收

- [x] 调用方表完成
- [x] 明确「不做破坏性删除」
- [ ] （可选）文件重命名 / re-export
