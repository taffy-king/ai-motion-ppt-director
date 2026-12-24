# AI Motion PPT Director（通用 AI 无缝大动效 PPT 总导演技能）

> 一套**通用的 Agent Skill**：把任意动漫/游戏角色、IP、品牌或主题，做成**翻页自带首尾帧 3D 纵深转场、零黑闪、防误触、文字与 Excel 图表 100% 原生可编辑**的 `.pptx` 演示文稿。

遵循标准 Agent Skills 规范，**一份技能通用于所有支持 Skill 的 AI 客户端**（如电脑豆包、Antigravity、Claude Code、Cursor 等）。配套视频教程中将选用**上手门槛最低的电脑豆包**作为全程演示环境，其他客户端用法完全一致。

---

## 核心特性

- **像总导演一样先访谈、再创作**：只需告诉 AI 目标角色或主题（例如 *“做一个符合雪之下雪乃气质的 15 页汇报 PPT”*），它会先拆解角色视觉锚点，主动询问参考图、风格基调、页数规格与出片渠道，**绝不硬套千篇一律的模板**。
- **4 大素材出片渠道透明选型**：在动工前直接讲清各平台成本、操作步骤与实测效果上限：
  - **电脑豆包（普通对话免费白嫖）**：0 费用、国内直连、中文极听话（上限约 `8.0~8.5/10`，本技能自动裁掉僵站尾帧并支持可选光流平滑）
  - **即梦（Jimeng） / 可灵（Kling）网页端**：国内直连、二次元一致性或物理光影更稳（上限 `9.0/10`）
  - **Google Flow（Nano Banana + Veo / Omni）**：画质与大跨景别丝滑度天花板（上限 `9.5~10/10`，自动切换高精细英文分镜提示词）
  - **接入生图/视频 API（全自动一条龙）**：支持先出关键底图审核确认，再批跑首尾帧并直出 `.pptx`
- **4 个确定性 Python 装配脚本，告别大模型盲写 XML 翻车**：
  - `scripts/prepare_videos.py`：自动检测运动边界裁掉开头静止与后半段僵站帧（不倍速），支持 `--smooth-anime` 双向光流去重补帧。
  - `scripts/detect_safe_boxes.py`：OpenCV 自动检测每张底图留白卡片的最大内接安全矩形，文字与图表绝不压角色脸。
  - `scripts/build_motion_pptx.py`：内置 **5 套视觉美学预设**（`anime_clean`、`comic_pop`、`editorial_luxury`、`cyber_neon`、`guofeng_ink`）与 **12 种响应式原生可编辑版式**（含原生可编辑 Excel 簇状柱形图/条形图与表格），自动写入四层三明治结构（底层静音视频 + 首帧海报帧 + 99% 纯色透明防误触盾牌 + `T×0.85` 延迟淡入 + 切页设「无」），并支持 `--wps-fallback` 兼容 WPS。
  - `scripts/verify_pptx.py`：自动审计每一页的视频、海报帧、盾牌、零误触 `withEffect` 时间轴与缩略图拼版。

---

## 12 种内置原生可编辑版式实测效果

![12 Layouts Preview](docs/preview_layouts.jpg)

---

## 快速安装与使用（通用技能，任选你习惯的客户端）

### 方式一：下载 `.zip` 直接导入（零命令行，适合电脑豆包等桌面客户端）

1. 打开本仓库右侧 **[Releases](../../releases)**，下载最新版的 **`ai-motion-ppt-director.zip`**（无需解压，根目录直接为 `SKILL.md`）。
2. 导入到你使用的支持 Skill 的 AI 客户端中（教程以门槛最低的**电脑豆包**演示：左侧点 **「插件 · 技能」** → 上传该 `.zip` 即可）。
3. 启用技能后，直接发一句话启动总导演访谈：
   > `用 ai-motion-ppt-director 技能，帮我制作一个符合雪之下雪乃气质的 15 页无缝大动效 PPT`

### 方式二：命令行 / Git 安装（适合 Antigravity / Claude Code / Cursor 等）

```bash
# 克隆到本地技能目录（或直接放入工作区 .skills/ 目录）
git clone https://github.com/jjkjhn457-boop/ai-motion-ppt-director.git

# 或通过通用 Agent Skills CLI 一键安装
npx skills add jjkjhn457-boop/ai-motion-ppt-director
```

本地运行脚本所需依赖（Python 3.10+ 且已安装 `ffmpeg` / `ffprobe`）：

```bash
pip install -r requirements.txt
```

---

## 仓库目录结构

```text
ai-motion-ppt-director/
├── SKILL.md                         # Skill 核心执行协议（阶段一访谈 → 阶段二出词 → 阶段三自动装配）
├── references/
│   ├── director-playbooks.md        # 角色视觉翻译、反单调机位语法、首尾帧接力链、中/英提示词模板
│   ├── platforms-and-apis.md        # 豆包免费 / 即梦 / 可灵 / Google Flow / API 选型与保姆步骤
│   └── deck-spec-schema.md          # deck_spec.json 5 套预设与 12 种版式规范
├── scripts/
│   ├── prepare_videos.py            # 自动裁尾帧 + 可选光流平滑 + 输出 clips_meta.json
│   ├── detect_safe_boxes.py         # OpenCV 自动识别底图留白安全区 + 视觉校对图
│   ├── build_motion_pptx.py         # 主题自适应四层三明治 PPTX 生成器（支持原生 Excel 图表）
│   └── verify_pptx.py               # XML/时间轴/防误触盾牌自动质检 + 静态缩略图拼版
├── examples/
│   └── sample_deck_spec.json        # 雪之下雪乃（anime_clean）示例配置蓝图
├── requirements.txt
└── LICENSE
```

---

## 手动脚本调用速查

如果你已经准备好了底图（`KF1..KF6`）和转场视频（`T1..T6`），也可以直接用 4 行命令跑通流水线：

```bash
python scripts/detect_safe_boxes.py --assets-dir ./assets --out-json ./work/safe_boxes.json
python scripts/prepare_videos.py --assets-dir ./assets --out-dir ./work/videos --fps 30
python scripts/build_motion_pptx.py --spec ./examples/sample_deck_spec.json --clips-meta ./work/videos/clips_meta.json --safe-boxes ./work/safe_boxes.json --out ./output/demo.pptx --static-qa ./work/_static_qa.pptx
python scripts/verify_pptx.py --pptx ./output/demo.pptx --static-qa ./work/_static_qa.pptx --qa-dir ./work/qa_slides
```

---

## License

[MIT License](LICENSE)
