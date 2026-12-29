# AI Motion PPT Director

> 通用的 **AI 无缝大动效 PPT** Agent Skill：将任意动漫/游戏角色、IP、品牌或主题，转化为**翻页自带首尾帧 3D 纵深转场、零黑闪、防误触、文字与 Excel 图表 100% 原生可编辑**的 `.pptx` 演示文稿。

遵循标准 Agent Skills 规范，通用于电脑豆包、Antigravity、Claude Code、Cursor 等所有支持 Skill 的 AI 客户端。

---

## 核心特性

- **总导演式需求访谈**：只需告知目标角色或主题（例如 *“制作一个符合雪之下雪乃气质的 15 页汇报 PPT”*），技能会自动拆解角色视觉锚点，主动确认参考图、风格基调、页数规格与素材渠道，按主题量身定制美学方案。
- **4 大素材生成渠道透明选型**：在动工前直接说明各路线成本、实操步骤与效果上限：
  - **电脑豆包（普通对话免费额度）**：零成本、国内直连、中文指令响应高（上限约 `8.0~8.5/10`，内置脚本自动裁除僵站尾帧并支持可选光流平滑）
  - **即梦（Jimeng） / 可灵（Kling）网页端**：国内直连、二次元一致性或物理光影更稳（上限 `9.0/10`）
  - **Google Flow（Nano Banana + Veo / Omni）**：画质与大跨景别运镜天花板（上限 `9.5~10/10`，自动输出高精细英文分镜提示词）
  - **接入生图/视频 API（全自动一条龙）**：支持先生成关键底图确认，再批量生成首尾帧并直出 `.pptx`
- **4 个确定性 Python 装配脚本，稳定直出可编辑 `.pptx`**：
  - `scripts/prepare_videos.py`：**支持乱命名素材全自动首尾帧视觉配对 + 接力链拓扑推导**（直接丢入平台原文件名即可，无需手动改名为 `KF1`/`T1`），自动裁掉开头静止与结尾僵站帧，默认保留原片帧率封装为 PowerPoint 硬件秒解的 H.264 Main 零 B 帧视频，并支持 `--smooth-anime` 双向光流去重补帧。
  - `scripts/detect_safe_boxes.py`：联动步骤 1 的视觉映射，OpenCV 自动检测每张底图留白卡片的最大内接安全矩形，确保文字与图表不遮挡角色。
  - `scripts/build_motion_pptx.py`：内置 **5 套视觉美学预设**（`anime_clean`、`comic_pop`、`editorial_luxury`、`cyber_neon`、`guofeng_ink`）与 **12 种响应式原生可编辑版式**（含原生可编辑 Excel 柱形图/条形图与表格），自动写入四层三明治结构（底层静音视频 + 首帧海报帧 + 99% 纯色透明防误触盾牌 + `T×0.85` 延迟淡入 + 切页设「无」），支持 `--wps-fallback` 兼容 WPS。
  - `scripts/verify_pptx.py`：自动审计每一页的视频嵌入、海报帧、防误触盾牌、零单击 `withEffect` 时间轴与缩略图拼版。

---

## 效果预览（15 页可编辑大动效模板示例）

![15-Slide Motion PPT Preview](docs/preview_layouts.jpg)

---

## 安装与使用

### 方式一：下载 `.zip` 直接导入（桌面客户端）

1. 前往 **[Releases](../../releases)** 下载 **`ai-motion-ppt-director.zip`**（无需解压，压缩包根目录直接为 `SKILL.md`）。
2. 在支持 Skill 导入的客户端中直接上传该压缩包（例如电脑豆包左侧 **「插件 · 技能」**）。
3. 启用后直接对话调用：
   > `用 ai-motion-ppt-director 技能，帮我制作一个符合雪之下雪乃气质的 15 页无缝大动效 PPT`

### 方式二：CLI / Git 安装

```bash
# 通过 Agent Skills CLI 安装
npx skills add taffy-king/ai-motion-ppt-director

# 或克隆到本地技能目录
git clone https://github.com/taffy-king/ai-motion-ppt-director.git
```

本地执行脚本所需依赖（Python 3.10+；已通过 `imageio-ffmpeg` 自动内置 FFmpeg，**无需单独安装系统 `ffmpeg` / `ffprobe` 或 `winget`**）：

```bash
pip install -r requirements.txt
# 国内网络可加清华源秒装：
# pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

---

## 仓库目录结构

```text
ai-motion-ppt-director/
├── SKILL.md                         # Skill 核心执行协议（阶段一访谈 → 阶段二出词 → 阶段三自动装配）
├── references/
│   ├── director-playbooks.md        # 角色视觉翻译、机位语法、首尾帧接力链、中/英提示词模板
│   ├── platforms-and-apis.md        # 豆包 / 即梦 / 可灵 / Google Flow / API 选型与操作步骤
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

## 脚本流水线速查

只需将生成好的全部底图和转场视频放进 `./assets`（**无需重命名**，自动视觉配对 `KF1..KFn` 与 `T1..Tm`），直接运行：

```bash
python scripts/prepare_videos.py --assets-dir ./assets --out-dir ./work/videos_trimmed
python scripts/detect_safe_boxes.py --assets-dir ./assets --clips-meta ./work/videos_trimmed/clips_meta.json --out-json ./work/safe_boxes.json
python scripts/build_motion_pptx.py --spec ./examples/sample_deck_spec.json --clips-meta ./work/videos_trimmed/clips_meta.json --safe-boxes ./work/safe_boxes.json --out ./output/demo.pptx --static-qa ./work/_static_qa.pptx
python scripts/verify_pptx.py --pptx ./output/demo.pptx --static-qa ./work/_static_qa.pptx --qa-dir ./work/qa_slides
```

---

## License

[MIT License](LICENSE)
