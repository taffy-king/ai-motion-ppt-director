# `deck_spec.json` 规范与万能版式手册

运行 `scripts/build_motion_pptx.py` 前，按本规范生成 `deck_spec.json`。脚本会自动读取 `clips_meta.json`（视频时长与延迟）和 `safe_boxes.json`（每张底图检测出的安全留白区），自动完成四层三明治装配与动画时间轴写入。

---

## 一、顶层 JSON 结构

```json
{
  "title": "雪之下雪乃主题汇报模板",
  "theme": {
    "preset": "anime_clean",
    "font_cn": "微软雅黑",
    "font_en": "Segoe UI",
    "primary": "#2B6CB0",
    "secondary": "#1B2A4A",
    "accent": "#C94A5A",
    "dark_ink": "#1A2233",
    "muted_ink": "#56637A",
    "card_bg": "#F9FBFE",
    "card_border": "#C5D6EC",
    "badge_text": "#FFFFFF"
  },
  "slides": [ ... ]
}
```

### 5 套内置风格预设（`theme.preset`）
只需指定 `preset`，即可获得匹配该美学的标题栏造型、圆角、阴影与卡片质感；同时允许用 HEX 覆盖任意色值：
- `anime_clean`：轻盈圆角卡片 + 柔和细描边 + 左侧竖色条标题（适合雪之下雪乃、校园青春、日常番、萌宠清新）。
- `comic_pop`：略带 `-1.2°` 斜切标题条 + 粗黑框 + 硬偏移漫画阴影（适合侦探小菲、P5、热血动漫、潮流游戏）。
- `editorial_luxury`：极简直角白卡 + 细灰边框 + 顶部精致横线与英文眉标（适合学术答辩、咨询报告、高端品牌）。
- `cyber_neon`：深色半透明卡片 + 霓虹亮色描边 + 等宽英文科技标签（适合科技发布、游戏赛博、AI 路演）。
- `guofeng_ink`：暖宣纸卡片 + 鎏金/朱红双层细框 + 印章式章节号（适合国风、文学、非遗、文旅汇报）。

---

## 二、每页公共字段

```json
{
  "id": "P02",
  "layout": "toc",
  "clip": "T1",
  "static_kf": null,
  "kf_key": "KF2",
  "safe_box": null,
  "title": "目录导览",
  "eng_tag": "CONTENTS // 04",
  "takeaway": "可选底部总结金句条"
}
```
- `static_kf`：仅第 1 页封面使用静态底图键名或路径（推荐填 `"KF1"`；也兼容 `"KF1.png"`、原文件名或绝对路径），此时 `clip` 设 `null`。
- `clip`：第 2～N 页填入 `clips_meta.json` 中的片段名（如 `"T1"`..`"T6"`）。
- `kf_key`：该页最终定格对应的底图名（如 `"KF2"`），用于自动从 `safe_boxes.json` 读取该底图的留白安全框。
- `safe_box`：可选覆盖 `[left, top, width, height]`（单位英寸，画布 `13.333 × 7.5`）；填 `null` 则自动采用 `safe_boxes.json` 的检测结果！

---

## 三、12 种原生可编辑版式（`layout` 字段）

所有版式均在当前页的 `safe_box` 内自动按比例排布，**100% 为原生 PowerPoint/WPS 可编辑对象**：

1. **`cover`**（封面页）
   - 字段：`badge`（左上角小标签，可选）、`main_title`（主标题）、`subtitle`（副标题）、`meta_line`（汇报人/日期，可选）。
   - `safe_box` 默认取底图底部干净区域（如 `[1.6, 5.15, 10.1, 2.05]`），也可显式传入侧边位置。
2. **`toc`**（2×2 或 4 行目录卡）
   - 字段：`items`: `[{"num": "01", "title": "...", "desc": "..."}, ...]`（2～4 项）。
3. **`chapter`**（章节过渡扉页）
   - 字段：`chapter_num`（如 `"PART 01"`）、`chapter_title`、`chapter_subtitle`、`bullets`（可选 2～3 条本章要点）。
4. **`cards_grid`**（2 / 3 / 4 张核心要点卡片）
   - 字段：`columns`（`1` 或 `2`，默认自动）、`cards`: `[{"tag": "01", "title": "...", "body": "..."}, ...]`、`takeaway`（可选）。
5. **`comparison`**（左右双栏对比：痛点 vs 解法 / 方案对比）
   - 字段：`left_col`: `{"header": "...", "points": ["...", "..."]}`、`right_col`: `{"header": "...", "points": ["...", "..."]}`、`takeaway`（可选）。
6. **`metrics_kpis`**（大数字核心指标 + 说明卡）
   - 字段：`kpis`: `[{"value": "94.6%", "label": "核心指标", "note": "较基线提升 +18%"}, ...]`（2～4 个）、`summary_points`: `["...", "..."]`（可选）。
7. **`chart_column`**（**原生可编辑 Excel 簇状柱形图** + 结论条）
   - 字段：`chart_title`、`categories`: `["Q1", "Q2", ...]`、`series`: `[{"name": "系列A", "values": [32, 48, ...]}, ...]`、`takeaway`（可选）。
8. **`chart_bar`**（**原生可编辑 Excel 水平条形图** + 结论条）
   - 字段：同 `chart_column`。
9. **`table`**（**原生可编辑 PowerPoint 表格**）
   - 字段：`headers`: `["维度", "方案A", "方案B"]`、`rows`: `[["成本", "低", "中"], ...]`、`takeaway`（可选）。
10. **`quadrant`**（2×2 矩阵 / SWOT / 优先级四象限）
    - 字段：`quadrants`: `[{"tag": "S 优势", "title": "...", "body": "..."}, ...]`（4 项）。
11. **`timeline`**（3～5 步推进路线图 / 时间轴）
    - 字段：`steps`: `[{"phase": "Phase 01", "title": "...", "desc": "..."}, ...]`（3～5 项）、`takeaway`（可选）。
12. **`ending`**（封底致谢页）
    - 字段：`main_title`（如 `"感谢聆听"`）、`subtitle`（如 `"THANK YOU FOR WATCHING"`）、`contact_tags`: `["汇报人：XXX", "Q&A 欢迎提问"]`。

---

## 四、安全字数纪律（防文字溢框）
- 标题栏主标题：≤ 12 个汉字。
- 每张小卡片正文：≤ 32 个汉字（两三行短句最清爽）。
- 表格列数：≤ 5 列，行数 ≤ 6 行。
- 图表分类数：3～6 项，系列数 1～3 组。
