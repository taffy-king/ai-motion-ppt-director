# 总导演美术与分镜手册（Director Playbooks）

本手册用于**阶段一（角色视觉翻译）**与**阶段二（首尾帧接力链 & 提示词编写）**。

---

## 一、角色 / 主题视觉翻译法则（严禁套用千篇一律模板！）

拿到任何角色或主题时，先拆解 **4 个视觉锚点**，再匹配最合适的 PPTX 排版预设（`theme.preset`）：

| 角色 / 主题类型举例 | 灵魂视觉元素 & 光影 | 推荐配色思路（HEX） | 推荐 `theme.preset` |
| :--- | :--- | :--- | :--- |
| **雪之下雪乃 / 清冷学院番角色** | 黑长直发丝、窗边午后逆光、红茶杯、浅灰格裙、漂浮光尘/轻雪/猫猫彩蛋 | 冰蓝 `#3B82C4` / 深藏青 `#1B2A4A` / 银白 `#F5F8FC` / 点缀绯红 `#C94A5A` | `anime_clean` |
| **侦探小菲 / P5 / 潮酷二次元** | 放射速度线、撕裂纸张、黑白棋盘格、白色粗贴纸描边、夸张大透视 | 炽红 `#E31E26` / 炭黑 `#141418` / 米白纸 `#FFFDF8` / 亮黄 `#FFD43B` | `comic_pop` |
| **职场述职 / 高级品牌 / 建筑设计** | 大留白、建筑光影、细线条几何、悬浮玻璃/金属材质、克制低饱和 | 深靛 `#1F2937` / 暖灰 `#F7F6F2` / 琥珀金 `#C89B3C` / 纯白 `#FFFFFF` | `editorial_luxury` |
| **赛博游戏 / 硬核科技 / AI 路演** | 深空黑底、全息光环、霓虹边光、半透明 HUD 数据玻璃卡片 | 深夜黑 `#0B1020` / 电光青 `#00D4FF` / 荧光紫 `#8B5CF6` / 亮白 `#F8FAFC` | `cyber_neon` |
| **古风角色 / 传统文化 / 文学汇报** | 宣纸纹理、水墨晕染、鎏金细线、朱砂印章、窗棂/竹影/花瓣 | 宣纸米 `#FAF6EE` / 墨黛 `#23272E` / 朱红 `#B83227` / 鎏金 `#C69C4E` | `guofeng_ink` |

### 角色一致性与可装配 4 条铁律
1. **锁死外貌锚点句**：先提炼 1 句 30～50 字的固定描述（发型、发色、瞳色、标志性服饰、配饰、画风），生成 `KF1..KFn` 时**一字不改**地放在每条提示词开头。
2. **双图参考法则**：生成 `KF1`（封面定调图）时传 1 张主角原图；生成 `KF2..KFn` 时，在支持的平台里**同时上传「主角原图 + 定调图 KF1」**，把画风和脸型彻底焊死。
3. **纯白平整卡片 + 零压边**：除封面深色标题带外，`KF2..KF6` 每一条都必须明确写死 **`平整纯白 / flat, pure-white`**（禁止只含糊写“留白卡片”导致生成半透明或深色底，影响 `detect_safe_boxes.py` 自动识别）；若主角有挥手/伸手动作（如 `KF6`），必须写明卡片与手部/发丝保持清晰间距、零重叠。
4. **死命令禁字**：每张底图提示词末尾必须声明：画面中绝不出现任何文字、字母、数字、LOGO 或水印，且内容卡片区域保持 100% 干净纯净留白。

---

## 二、打破单调：4 大王牌机位 + 3 套页数接力链

### 反呆板机位语法（不要每页都是“左人右字”！）
- **封面 `KF1`**：主角居中或略偏上，做欢迎/回眸/冲向镜头等标志动作；底部约 28%（或纯净侧区）留出深色/高对比标题区。
- **目录 / 右人页 `KF2`**：主角在右侧近景（可带道具朝镜头伸展制造纵深），左侧留出约 55%～60% 纯净大白卡/纸卡。
- **章节扉页 `KF3`**：主角切到左侧中远景（换场景动作，如转身推门、走过长廊、展开卷轴），右侧留出约 50% 竖向卡片。
- **内容机位 A `KF4`**：主角回到右侧贴脸半身特写（强情绪表达/思考/递道具），左侧留出 58% 清晰内容卡。
- **高实用王牌机位 `KF5`（必做！）**：主角缩到左侧（或右下角探头），右侧/中央留出 **62%～78% 巨幅平整纯白/米白卡片**——专门用来装原生 Excel 柱状图、数据表格、四象限和路线图！
- **封底 `KF6`**：主角做谢幕/微笑挥手/告别姿势，留出对称纯净卡片放「感谢观看 / Q&A」。

### 3 套标准接力链（铁律：相邻页 `上一页尾图 === 下一页首图`）

#### 链 1：极简练手版（5 页 · 5 图 + 4 视频）
- `P01 封面 (KF1)` → `T1 (KF1→KF2) P02 目录` → `T2 (KF2→KF3) P03 章节/痛点` → `T3 (KF3→KF5) P04 数据/核心方案` → `T4 (KF5→KF6) P05 封底`

#### 链 2：标准 15 页高性价比复用链（6 图 + 6 视频，最推荐！）
- **6 段视频定义**：
  - `T1`: `KF1 → KF2`（封面 → 目录）
  - `T2`: `KF2 → KF3`（目录 → 第 1 章）
  - `T3`: `KF3 → KF4`（章节 → 右人内容页）
  - `T4`: `KF4 → KF5`（右人内容页 → 左人宽屏数据页）
  - `T5`: `KF5 → KF3`（**闭环关键！**左人宽屏页 → 下一章章节页）
  - `T6`: `KF5 → KF6`（左人宽屏页 → 封底）
- **15 页排布**：
  - `P01 (静态 KF1)` → `P02 (T1)` →
  - 第一章循环：`P03 (T2)` → `P04 (T3)` → `P05 (T4)` →
  - 第二章循环：`P06 (T5!!)` → `P07 (T3)` → `P08 (T4)` →
  - 第三章循环：`P09 (T5!!)` → `P10 (T3)` → `P11 (T4)` →
  - 第四章循环：`P12 (T5!!)` → `P13 (T3)` → `P14 (T4)` →
  - `P15 封底 (T6)`

#### 链 3：高配换色 15 页旗舰链（9 图 + 12 视频）
- 在链 2 基础上，把第 2、4 章的章节图与宽屏图做**主题撞色切换**（如冰蓝昼景 ↔ 暖橘夕阳窗景；炽红黑金 ↔ 祖母绿黑金），通过新增 3 张底图与 6 段过渡视频实现全片 0 视觉疲劳。

---

## 三、提示词模板库（中文平台 & Google Flow 英文双版）

### A. 中文平台模板（电脑豆包 / 即梦 / 可灵）

**关键底图模板（`KF1..KFn`）**：
```text
严格参考上传图片中的角色【固定角色外貌锚点：发色发型、瞳色、服饰配饰】，保持五官比例、服装细节与画风高度一致。
16:9 横屏 PPT 【页面类型：封面 / 目录 / 章节 / 数据宽屏 / 封底】底图。
画面构图：【角色站位（左侧/右侧/居中）+ 景别（远景/近景/贴脸特写）+ 鲜活自然姿势与道具】。
留白卡片区：在画面【左侧/右侧/底部，占屏约 XX%】保留一块平整、轮廓干净、100% 纯净【纯白/暖米白/半透明冰白】的无字内容卡片，专门用于后期排版文字和图表。
视觉风格与光影：【专属画风 + 背景场景 + 主辅色系 + 氛围微粒】。
严格约束：16:9 宽屏高清，边缘整洁，画面与卡片内绝对不要出现任何文字、英文字母、数字、LOGO 或水印。
```

**首尾帧转场视频模板（`T1..Tm`）**：
```text
严格从首帧画面无缝流畅过渡到尾帧画面，角色五官、发型与服装全程严格保持一致，禁止任何闪切、叠化、淡入淡出或人物变形。
镜头与动作：【写清从首帧到尾帧的物理运动，例如：镜头顺滑右移并轻微推近，主角轻盈转身走至画面右侧，发丝与衣角随风自然飘动；同时原本的装饰元素向两侧散开，左侧缓缓展开一张干净的浅色无字内容卡片并稳稳定格为尾帧构图】。
节奏要求：动作干脆利落、前 2.5 秒内完成主要位移与卡片展开，结尾自然稳住不晃动；画面中不要出现任何文字或水印。
```

### B. Google Flow 专属英文模板（Nano Banana 生图 + Veo / Omni 首尾帧）

**Keyframe Prompt (English)**：
```text
Strictly maintain the exact face, hairstyle, eye color, outfit details, and art style of the character in the reference image(s).
16:9 widescreen presentation slide background for a [Cover / Table of Contents / Chapter Divider / Wide Data Slide / Ending].
Composition: [Character position, framing scale, expressive natural pose & prop].
Clean Layout Space: Reserve a large, flat, clean blank [warm cream / crisp white / frosted ice-white] content card occupying approximately [55-72%] on the [left / right / center-right] side, completely empty for typography and charts.
Art Direction & Lighting: [Tailored anime / editorial / cinematic lighting, palette, subtle atmospheric particles].
Strict Constraints: Ultra-clean 16:9 widescreen illustration. Absolutely NO text, NO letters, NO numbers, NO UI labels, NO watermarks anywhere in the image or inside the blank card.
```

**First-to-Last Frame Transition Prompt (English)**：
```text
Seamless continuous single-take transition strictly from the exact start frame to the exact end frame. Preserve the character's exact face, hair, and outfit throughout with zero morphing, zero cuts, zero cross-dissolves, and zero flicker.
Camera & Motion: [Describe smooth camera pan/dolly/arc + character's continuous physical action + cleanly gliding the previous card off-screen while sliding the new flat pure-white card into its exact end-frame position].
Pacing: Crisp, fluid cinematic motion completing the full transition smoothly and settling cleanly into the exact final composition. Zero text, zero watermarks.
```

> **转场提示词避坑 3 条铁律（写完必查）**：
> 1. **严禁在正向动作描述里出现 `fade` / `fades` / `淡入`**（容易诱发首尾帧模型偷懒做成交叉叠化破坏一镜到底），一律改用 `slides smoothly open` / `glides cleanly away`。
> 2. **必须显式清走上一页卡片**：只要首帧有白卡，动作描述里必须写明原卡片滑出画面、新卡片平滑展开到尾帧位置，避免画面残影。
> 3. **角色左右换边必须配运镜桥接**：如 `KF3(左)→KF4(右)`、`KF4(右)→KF5(左下)`，必须写明相机顺滑横移/弧形摇镜带动构图切换，杜绝人物凭空瞬移。

---

## 四、素材验货红线（告诉用户哪些抽卡必须重抽）

- **底图必须重抽**：白卡内部出现乱码文字/假字条；角色脸型严重跑偏；白卡太小或被头发/翅膀斜穿截断。
- **视频必须重抽**：中间出现硬闪切（cut）或黑屏淡入淡出；角色中途突然换脸/多出手指；尾帧停住后与目标底图构图明显不一致（会导致翻到下一页瞬间跳帧）。
- **无需重抽（脚本可自动救回）**：视频后半段站着不动发呆 1～2 秒（`prepare_videos.py` 自动裁掉）；画面有轻微 12fps 动漫卡顿（加 `--smooth-anime` 自动光流补帧）。
