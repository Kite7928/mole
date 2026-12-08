# 公众号排版主题包

## 概览

写作台 → 主题选择 → `gzh_theme_service` 渲染（`#nice` + 内联 CSS）→ 手机预览 / 推微信草稿。

主题规范融合：

- **doocs/md**：经典蓝、容器化渲染、内联样式
- **gzh-design-skill**：多主题气质、适用场景、关键词下划线 CSS

## 主题列表

| ID | 名称 | 默认 |
|----|------|------|
| moyu-green | 摸鱼绿 | 推荐默认 |
| red-white | 古典红白 | |
| graphite | 石墨极简 | |
| zen | 留白禅意 | |
| moyu-ticket | 摸鱼票据 | |
| olive | 橄榄手记 | |
| default | 经典蓝 | 兜底 |
| violet | 品牌紫 | |

CSS：`backend/app/templates/gzh_themes/*.css`

## API

- `GET /api/preview/themes`
- `POST /api/preview/convert/theme` `{ markdown, theme, inline_css, with_validation }`
- `POST /api/preview/validate` `{ html }`
- `POST /api/wechat/publish` body 含 `theme`
- `POST /api/wechat/publish-draft/{article_id}?theme=moyu-green`

## 写作台

- 右侧「排版主题」面板
- 微信手机预览使用主题 HTML
- 本地记忆：`article-create:gzh-theme`
- **服务端持久化**：`articles.gzh_theme`（保存/更新草稿时写入；重新打开编辑会恢复）
- **切换主题自动回写**：已有服务端草稿时，改主题 600ms 防抖静默 `PUT` 更新
- **编辑已有文章**：不会被本地推荐主题覆盖（以服务端字段为准）
- 草稿箱卡片展示主题徽章
- 按文章 ID 推草稿：优先 query `theme`，否则用文章已存 `gzh_theme`

## 下划线标记

正文支持 `++重点短语++` 与 `<u>`，渲染时套用主题 `underline` CSS。
