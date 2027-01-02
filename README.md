# 弧光 · maimai Live2D 手元

---

## 省流（人类编写版）

### 安装使用

> 需要安装：ffmpeg/chrome/nodejs/python

建议直接让大肥鱼（或者其他agent）驾驶本仓库。示例提示词：

- 根据本项目，利用`v2-14nene-unit`模型，将xx文件夹下的adx转为带人物的完整谱面视频，保存到xxx。过程中保留手序文件到xxx，留待后续我修改。
- 根据本项目，利用`v2-14nene-unit`模型，将xx.adx转为带人物的完整谱面视频，使用手序文件xxx。
- xx.adx的手序文件是xxx.json，1:30秒的连续4h划条希望改为左侧的手处理。

### 能否替换谱面？

基本上是可以的，需要是标准adx格式（后缀zip也可以，但里面要有maidata.txt、音乐和封面）

如果出现谱面解析报错可以报issue附上哪首歌（或者自制谱附adx）

### 能否替换模型？

比较复杂。

- sekai的模型，基本可以不动代码只调整配置文件（主要是指定哪些mesh是手掌判定点，哪些骨骼是胳膊，哪些对应的是身体，要用哪个手型诸如此类）。但是目前试过的模型有限，效果很难保证。
- 其他类型的模型，如果是绑了手臂权重参数的（比如邦邦的模型）理论上可以实现，但可能要对仓库代码进行较大调整（短期内没有实现计划）。如果没有手臂权重，我觉得很难。

### 为何月总？

最初按身高1.6m，机台圆心高1.2m，半径25cm设定比例。v0.2.1 保留身高和圆心高度，默认半径改为23cm，给转腰和屈肘留出余量。这一比例虽然符合三次元人类舞萌玩家和机台的比例关系，但是投影到二次元时，手掌、手臂和身体在一个平面上展现，会出现透视冲突，典型现象是手臂无法在没有伸缩或奇怪角度的情况下触及所有按键。

因此，目前的处理思路<s>借口</s>是，由于近大远小的透视关系，手掌比身体具有更大的放大比例（宁宁两套 unit 默认1.05倍），前臂和上臂放大比例逐渐减小。手臂伸缩被解释为与屏幕法线的夹角变化导致在平行屏幕方向投影长度的变化。

👆实际实现与上述表述略有区别，以实际效果为准。

> <s>其实是前期开发计划制订时没有注意到完成判定需要拉长手臂，被6.3astra自作主张决定了，将错就错了😕</s>

仓库支持了一个native模式，在关闭了手臂伸缩机制的情况下，针对一个尺寸更小的判定圆设计动作。但是总体来说效果不如带收缩的版本。

本项目的一个预期目标是以motion3.json方式分发动画文件，可以直接加载到诸如Live2DViewerEX / WebGAL等播放器进行播放。目前虽然保留了导出接口，但由于手臂伸缩机制的存在，无法保证本项目导出的手元动画和直接使用第三方播放器播放motion3.json得到的效果一致。

---

从带 `maidata.txt` 和 `track.mp3` 的谱面输入包生成标准 Cubism 3 动作。从机台视角观察玩家。可单独播放谱面，也可叠加角色、显示控制点及腕角，按帧检查内外键纵连、扫键、交互、星星启动与错位。支持 1080p60 带音轨成片、VP9 Alpha WebM 和带独立灰度蒙版的双 MP4 导出。

[V2 逐谱验收](artifacts/RESULTS.md) · [15nene_unit 验收](artifacts/RESULTS-15nene_unit.md) · [模型预设与换装](docs/MODELS.md) · [模型可达性数据](docs/evidence/reachability.json) · [验收要求](GOAL.md)

生成、预览和验收优先使用 **`v2_15nene_unit`**。三首歌的全部 13 张谱面各生成 V2 和 `15nene_unit` 两套动作，配置中也可选 `v2_14emu_unit` 预设。当前 V2 报告 13 / 13 通过，按内外键交替、帧间扫键、WiFi 双手展开、错位划星、共划组和双弧交点换手等规则命中 8,623 / 8,623 个接触。按键和滑轨控制点误差最大 0.076 px。计入宽 TOUCH 和分掌滑轨的掌面间隙后，位置误差最大 18.613 px。时间偏差最大 16.567 ms，其中 25 个接触超过 8 ms 的目标。只接受外键中心会排除 21 次内屏击打。固定 60 Hz 画面漏采 18 个接触。55 条轨迹推迟起划，按原谱时钟逐时检查的 `follow_misses` 为 100。详见[验收口径](#验收口径)。

**先看手法**　[15 秒 V2 样片](artifacts/videos/technique-v2-unit.mp4)采用原速和原声。[四分之一速慢放](artifacts/videos/technique-slow-v2-unit.mp4)单独展示《系ぎて》的五组短双星和 17 连。慢放直接从运动曲线以 240 Hz 取样，输出 60 FPS 的无声方形局部画面。慢放 4.87 秒看从 7 键划向 4 键的跨身动作，15.38 秒看纵连第一击。

| 原速样片 | 原曲位置 | 观察重点 |
| --- | --- | --- |
| 0–4.35 s | 系ぎて 120.72–123.51 s | [触摸接双星](docs/evidence/tsunagite-d6-v2/touch-feed.jpg)，先向内收掌，再沿圆弧展开。1.72 秒看[右臂跨身的连续六帧](docs/evidence/tsunagite-d6-v2/crossing.jpg) |
| 4.35–5.02 s | 系ぎて 124.096–124.771 s | [高速纵连](docs/evidence/tsunagite-d6-v2/jacks.jpg)，右手内屏 A1 与左手外键 1 交替，中间每一击另一手都离开机台 |
| 6–9 s | 系ぎて 49.77–51.12 s | [长双弧](docs/evidence/tsunagite-d6-v2/handoff.jpg)，触摸后立即衔接，在顶端交换后半段 |
| 9–12 s | ウミユリ海底譚 7.25 s | [4、5 键同押](docs/evidence/umiyuri-d5-v2/low-keys.jpg)，掌心不变，大臂收回身体两侧 |
| 12–15 s | 7 Wonders 110.25–113.25 s | 看连续击打低键时的肩、肘和腕 |

[手法与低键实测对照](artifacts/RESULTS.md)列出各曲低键投影和三档播放速度下的掌心、肘部加速度。V2 的三首最高难度同侧打 4、5 键时，大臂偏离竖直向下的中位角为 10.8–13.4°。

**星星启动**　[9 秒 V2 样片](artifacts/videos/launch-v2-unit.mp4)前 3 秒看《7 Wonders》等待一拍再划，接着看《系ぎて》长等待后快速划动、海底譚和 WiFi。逐帧图分别标出击打、等待、启动前 20 ms、启动、划动和终点。

| 谱面 | 星头击打 | 等待 | 星星启动 | 划动时长 |
| --- | ---: | ---: | ---: | ---: |
| [7 Wonders · `7bV15[1:1]`](docs/evidence/7-wonders-d5-v2/launch.jpg) | 5.0000 s | 357.1 ms | 5.3571 s | 1,428.6 ms |
| [系ぎて · `8<5[0.8721##0.1689]`](docs/evidence/tsunagite-d6-v2/launch.jpg) | 10.3924 s | 872.1 ms | 11.2645 s | 168.9 ms |

[V2 起划明细](artifacts/SLIDES.csv) · [15nene_unit 起划明细](artifacts/SLIDES-15nene_unit.csv) · [13 处指定等待秒数的谱面记号](artifacts/RESULTS.md#谱面指定的等待秒数)

**肩袖与待机**　[11 秒 V2 样片](artifacts/videos/shoulder-v2-unit.mp4)的前 4 秒是回框待机和首次击打，后 7 秒是《7 Wonders》快速转臂。片中 5.25 秒和 9.75 秒分别对应原曲 111.50 秒和 116.00 秒。可看[肩袖局部对照](docs/evidence/7-wonders-d5-v2/shoulder-pilot.jpg)和[整圈滑条时的抬手避让](docs/evidence/tsunagite-d6-v2/rest.jpg)。

**其他片段**　[26 秒 V2 样片](artifacts/videos/demo-v2-unit.mp4)从《系ぎて》连续绕圈开始。从第 5 秒看《7 Wonders》的相邻键交互，第 11 秒看击打星头后先处理其他音符再划到终点。[8 秒扫圈对照](artifacts/videos/roll-v2.mp4)展示转肘和扫圈的对照回放。整曲和样片均放在 `artifacts/videos/`，视频不随 Git 分发。

三份标准动作用下面的文件名标识，生成位置为 `artifacts/`，基线存档目录为 `artifacts/v0.2.1/`。大文件不随源码分发。运行 `uv run maimai batch` 可从本地的三个 ZIP 重新生成。

| 最高难度 | 标准动作 | 整曲手元 | 画面抽查 |
| --- | --- | --- | --- |
| 7 Wonders · Master | `7-wonders-d5-v2.motion3.json` | [MP4](artifacts/videos/7-wonders-d5-v2.mp4) | [交互](docs/evidence/7-wonders-d5-v2/trill.jpg) · [WiFi 展开](docs/evidence/7-wonders-d5-v2/fan.jpg) · [七点扫键](docs/evidence/7-wonders-d5-v2/contacts.jpg) |
| 系ぎて · Re:MASTER | `tsunagite-d6-v2.motion3.json` | [MP4](artifacts/videos/tsunagite-d6-v2.mp4) | [腕角](docs/evidence/tsunagite-d6-v2/wrist.jpg) · [下蹲与侧移](docs/evidence/tsunagite-d6-v2/posture.jpg) · [错位](docs/evidence/tsunagite-d6-v2/late-slide.jpg) |
| ウミユリ海底譚 · Master | `umiyuri-d5-v2.motion3.json` | [MP4](artifacts/videos/umiyuri-d5-v2.mp4) | [滑轨](docs/evidence/umiyuri-d5-v2/slide.jpg) |

![机台视角与腕角](docs/evidence/tsunagite-d6-v2/wrist.jpg)

## 运行

在仓库根目录使用 Python 3.14+、uv、Node.js 24、pnpm、ffmpeg 和 ffprobe。浏览器自动化使用 playwright-core 和现有 Chrome，按顺序查找 `CHROME`、agent-browser 的浏览器目录、`/usr/bin/chromium`、`/usr/bin/google-chrome`。如有必要先设 `export CHROME=/path/to/chrome`。需要 WebGL 2，无独显的环境可用 Chrome SwiftShader。

```sh
uv sync --locked
pnpm install --frozen-lockfile
uv run maimai presets
uv run maimai probe
uv run maimai batch
pnpm preview
```

默认配置 [config/config.yml](config/config.yml) 选择 `v2_15nene_unit`。`uv run maimai presets` 列出可用预设、输出后缀与取景。`--model` 接受预设名、模型目录或 `model3.json`。如何只用 YAML 更换同族模型见[预设表和配置步骤](docs/MODELS.md)。打开[本地预览](http://127.0.0.1:4173/)。用 `PORT=4180 pnpm preview` 可更换端口。服务仅监听本机。清单、动作或报告更新后重启预览。移动项目或清理 `tmp/` 后需重新生成清单。

- 使用曲目下拉框选择曲目和 `&inote_N` 编号。同一张谱面已生成多套动作时，可用旁边的模型下拉框切换。切换会暂停播放并保留当前时刻、速度和控制点标记。页头“投影方式”下拉框可切换 `cabinet` 与 `native`（URL 参数 `rig=native`），切换保留曲目、动作和当前时刻；native 模式不显示验收指标。默认生成每首最高非空难度。要在页面中看完 13 个难度，改用 `uv run maimai batch --all-difficulties`。
- 点击画面或按空格播放、暂停。拖动进度条定位。焦点在页面上时，用左右方向键步进一帧，Shift 加方向键步进 1 ms。可选 0.25× 至 1.25× 播放，右下角可开关掌心标记、“肩肘腕”辅助线或进入全屏。
- [叠加预览](http://127.0.0.1:4173/?song=7-wonders-d5-v2&t=22.59) 和 [独立谱面](http://127.0.0.1:4173/?song=7-wonders-d5-v2&view=chart&t=22.59) 共用音频和时间线。独立模式把同一判定环放大到屏幕中央。叠加模式直接显示 1080p 坐标，R 是角色右手，L 是角色左手。
- 动作、共享时间线和 moc3 的 SHA-256 与报告匹配时，页底展示指标。从“定位手序”选择帧间接触、多点扫键、掌面与触摸弧线、外圈扫键、星头换手、长星留尾与休息、双掌分侧接轨、提前消轨、内外键纵连、触摸接滑轨、WiFi 双手展开、抬手避让、回框待机、错位起划、快速交互、星星启动或 4、5 键姿势。选择后按 `[` 和 `]` 逐项后退或前进。运动中的双手可能交叉，标记颜色跟随手本身。
- [从 17 连第一击开始](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=jack&t=124.09577466427446&rate=0.25)，按 `]` 逐击看手别、内外键、触点误差和另一手的离面距离。[触摸接双星](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=120.71739628589607&rate=0.25)可按相同方式查看触摸、起划和终点，并显示实际划动时间。[双弧交点](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=50.45893983460519&rate=0.25)可查看交换瞬间。单独播放谱面时，1 键纵连仍显示原始的同号 TAP。
- [从 5 秒的星头开始](http://127.0.0.1:4173/?song=7-wonders-d5-v2&inspect=launch&t=5)按 `]`，依次查看等待中、谱面启动和终点。选中后，页底会显示等待时间和滑轨时长。若手晚于星星启动，还会标出错位延迟和实际起划时刻，见 [WiFi 起划](docs/evidence/7-wonders-d5-v2/launch-guide.jpg)。只运行 `maimai chart` 时也能定位星星，查看[独立谱面示例](docs/evidence/tsunagite-d6-v2/launch-guide.jpg)。也可以[只看星星和轨迹](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=launch&view=chart&t=10.3923720675)。[定位抬手避让](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=dodge&t=6.283333333333)后可前后查看停靠姿势。
- [从 4、5 键同押开始](http://127.0.0.1:4173/?song=umiyuri-d5-v2&inspect=low&t=7.25&wrists=1&rate=0.25)，在“4、5 键姿势”中按 `[` 和 `]` 前后查看。辅助线连接肩、肘、腕与掌心。下方按画面从左到右列出两侧大臂偏离竖直向下的角度和小臂投影长度，跨身击打单独标注。[双押界面截图](docs/evidence/umiyuri-d5-v2/low-guide.jpg)和[跨身转肘定位](http://127.0.0.1:4173/?song=tsunagite-d6-v2&t=121.4666667&wrists=1&rate=0.25)可供对照。
- 在《7 Wonders》Master 的“多点扫键”中，104.450 秒起的最后四步覆盖七个触点。时间旁列出实测用手和相对谱面时刻的偏差，负数表示提前。WiFi 可分起划、展开、收尾查看，按实际划动时间定位。
- [绕圈转腕](http://127.0.0.1:4173/?song=tsunagite-d6-v2&wrists=1&t=120.76666667)可查看连续快速动作中两手的肘、腕、掌心和相对夹角。[剪辑预览](http://127.0.0.1:4173/?song=7-wonders-d5-v2&view=clean&layer=model&t=22.59)可切换图层并载入本地背景。辅助线默认关闭，不写入成片和透明素材。[扫圈慢放](http://127.0.0.1:4173/?song=7-wonders-d5-v2&wrists=1&rate=0.25&t=110.9)直达《7 Wonders》扫圈片段。

### 音符流速和大小

`preview.note_speed` 默认为 2.4，单位是每秒经过的判定环半径数。音符提前 `1.28 / note_speed` 秒出现，默认约 533 ms。`preview.note_size` 默认为 1.5，23 cm 半径下 TAP 的标称直径约为 88.32 px。高速纵连使用同样的 TAP 贴图大小和亮度，内外键提示与实际按压反馈另画。上述设置只改谱面显示，星星的等待时间和判定时刻都保持原谱数值。

```sh
uv run maimai chart 'maimai-assets/adx/[DX] 7 Wonders.zip' -d 5 --note-speed 2.4 --note-size 1.5
```

`generate`、`batch` 和 `scripts/render-videos.py` 也可用这两个选项临时覆盖。修改后重新生成时间线，已有动作的 `video` 命令直接读取生成时保存的设置。

## 单曲、复验与导出

```sh
# 仅解包和解析，生成独立预览。无需启动 Chrome 或读取模型。
uv run maimai chart 'maimai-assets/adx/[DX] 7 Wonders.zip' -d 4

# 也可以把上一步解包后的目录作为输入
uv run maimai generate artifacts/media/7-wonders -d 4 \
  --model public/models/15nene/v2_15nene_unit/v2_15nene_unit.model3.json \
  --output artifacts/custom.motion3.json

# 三首默认难度的生成与实际浏览器验收
uv run maimai batch
uv run maimai verify 7-wonders-d5-v2 tsunagite-d6-v2 umiyuri-d5-v2

# 生成和验证全部难度，不带参数的 verify 遍历清单内所有带动作的曲目
uv run maimai batch --all-difficulties
uv run maimai verify
node scripts/sweeps.mjs
node scripts/phrases.mjs
node scripts/technique.mjs
node scripts/check-launches.mjs --all-difficulties
node scripts/check-shoulders.mjs --all-difficulties
uv run python scripts/check-posture.py
uv run python scripts/check-slides.py
uv run maimai report

# 两项独立诊断。默认动作含帧间扫键和错位，以下两条分别预期返回非零
uv run maimai verify --strict-frames 7-wonders-d5-v2
uv run maimai verify --strict-slides 7-wonders-d5-v2

# 逐帧输出本地 MP4。用 --start 和 --seconds 可快速导出片段
uv run maimai video 7-wonders-d5-v2 --start 22 --seconds 2
uv run maimai video 7-wonders-d5-v2
uv run maimai video tsunagite-d6-v2
uv run maimai video umiyuri-d5-v2
uv run maimai audit 7-wonders-d5-v2 tsunagite-d6-v2 umiyuri-d5-v2
node scripts/check-video.mjs 7-wonders-d5-v2 tsunagite-d6-v2 umiyuri-d5-v2
uv run maimai report
bash scripts/demo.sh --technique
node scripts/technique.mjs --slow
bash scripts/demo.sh --launch
bash scripts/demo.sh --shoulder
bash scripts/demo.sh

# 可选。为 15nene_unit 另建全部动作，保留 V2 的文件和清单项
uv run maimai batch --all-difficulties --model 15nene_unit
uv run maimai verify
node scripts/sweeps.mjs --legacy
node scripts/phrases.mjs --legacy
node scripts/technique.mjs --legacy
node scripts/check-launches.mjs --all-difficulties
node scripts/check-shoulders.mjs --all-difficulties
uv run python scripts/check-posture.py --legacy
uv run maimai report

# 单元测试与浏览器交互测试
uv run pytest
pnpm run test:browser
uv run ruff check live2d_maimai tests scripts/*.py
uv run ruff format --check live2d_maimai tests scripts/*.py
pnpm exec prettier --check 'live2d_maimai/frontend/**/*.{mjs,js,css,html}' tests/browser.mjs 'scripts/*.mjs'
```

`scripts/demo.sh`、`scripts/phrases.mjs`、`scripts/technique.mjs` 和 `scripts/sweeps.mjs` 默认选择 V2。传入 `--legacy` 可为 `15nene_unit` 生成相应的样片及证据。`scripts/check-posture.py` 同样支持 `--legacy`。运行前需在本机完成对应模型三首最高难度的 `verify`。脚本在临时目录里关闭身体动作与表情，再做一次完整的求解和独立回放。

`node scripts/check-launches.mjs` 和 `node scripts/check-shoulders.mjs` 默认检查 V2 三首最高难度，也可以传一组具体的曲目 ID。`--all-difficulties` 在 `check-launches.mjs` 中遍历清单里所有带 `profile` 的曲目，在 `check-shoulders.mjs` 中遍历所有带 `checks.shoulders` 的预设曲目。需要先执行 `verify`。前者逐条检查浏览器画出的星星和剩余轨迹，后者逐侧统计肩袖重叠。发现绘制时钟错误或肩袖完全分离时，相关脚本会返回非零状态。

`node scripts/technique.mjs` 生成纵连、短双星、跨身下划、长双弧和低键同押五张图。按 `--slow` 模式运行时只导出四分之一速样片。可选 `--reference tmp/previous` 会读取另一份保留了三首最高难度动作、时间线、实测报告和 `tmp/*.contacts.json` 的工作目录。工具用同一相机分别回放参考动作与当前动作，将两份动作放在同一张低键图上，并生成 `artifacts/evidence/technique-v2.json`。未提供参考目录时，同一幅图展示当前动作和肩肘腕辅助线。

需要跨版本核对手序时，可传入已验收的工程目录，例如 `uv run python scripts/check-posture.py --reference tmp/previous`。这个目录需要保留生成时的 `artifacts/`、`tmp/catalog.json` 及回放原始值。脚本从两次回放的判定明细配对同一音符，核对用手和起止时刻，再比较每个保持和滑轨采样点。`15nene_unit` 加 `--legacy`。对照快照不随仓库分发。

`scripts/check-slides.py` 在临时目录用原谱时钟重新生成 V2 的全部难度，需先生成并验证 V2 全部 13 张谱面。脚本对动作内容不同的谱面重新做浏览器验收，把对照中未通过的项目也保留在[起划对照数据](docs/evidence/slide-clock-comparison-v2.json)中，默认动作和清单不变。

批量导出使用 `uv run python scripts/render-videos.py`（在仓库根目录运行），统一处理多输入、多难度选择、完整 MP4/透明双 MP4/WebM、单任务时间范围、输出目录、模型与配置透传、手序加载/暂存、Chrome/GPU 选择及 manifest 汇总。例如：

```sh
# 默认处理 maimai-assets/adx/*.zip 的每首最高难度，输出到 artifacts/videos/render
uv run python scripts/render-videos.py

# 指定多首/目录，按难度名称选择，仅谱面成片
uv run python scripts/render-videos.py 'maimai-assets/adx/[DX] 7 Wonders.zip' 'maimai-assets/adx/[DX] 系ぎて.zip' --difficulty master --mode chart

# 单任务片段，透明双 MP4，指定模型和 Chrome 包装脚本
uv run python scripts/render-videos.py 'maimai-assets/adx/[DX] 7 Wonders.zip' -d 5 --format mp4-pair --layer overlay --start 22 --seconds 2 --model v2_15nene_unit --chrome tmp/scripts/chrome-nvidia.sh

# 只打印展开后的任务与命令，不执行
uv run python scripts/render-videos.py --dry-run --all-difficulties
```

难度名称 `easy/basic/advanced/expert/master/remaster` 与 `maidata` 保持同步，也支持数字难度键、`highest`（默认）和 `all`。`--format` 可选 `video`、`mp4-pair`、`webm`、`both`。`--mode chart` 或 `--no-motion` 只导出谱面，`--layer` 指定透明图层。`--start` 和 `--seconds` 只用于单个任务。默认跳过已有完整输出，换过模型设置或修改过手序后可用 `--force` 重跑。输出目录的 `manifest.json` 和 `logs/` 记录每个任务。

`-j/--jobs` 控制并行曲目数。先并行生成，等曲目清单更新完成后再并行渲染。`--render-jobs` 控制每首曲目同时渲染的分段数。两者乘积是同时运行的渲染浏览器数上限。内存有限时可从 `-j 2 --render-jobs 1` 开始。`--fail-fast` 会按顺序处理任务，首次失败后取消后续任务。`--model-config` 可加载一个模型预设的 YAML，和 `maimai generate` 共用校验及输出命名。并发写入同一 ID 的限制见 [批量执行说明](KNOWN_ISSUES.md#批量执行脚本待办)。

使用 `uv run maimai --config config/config.local.yml generate ...` 可加载其他 Pydantic V2 配置。所有生成命令都会打印曲目 ID。输入可为 ZIP 或目录，支持单一嵌套曲目目录，封面 `bg.png` 可缺省。编码为 UTF-8，可带 BOM。只读指定的三个文件。音符落在实际音频外、模型不可达或谱面语法不支持时，生成器报错，避免静默删音符。

| 位置 | 内容 |
| --- | --- |
| `artifacts/<曲目>-d<N>-v2.motion3.json` | `v2_15nene_unit` 交付动作（预设后缀 `-v2`）。三首依次使用 7-wonders、tsunagite、umiyuri，其他输入使用路径摘要 |
| `artifacts/<曲目>-d<N>.motion3.json` | `15nene_unit` 使用无后缀原名；`v2_14emu_unit` 使用 `-emu-v2` 预设后缀；未匹配预设的模型追加路径摘要。仅谱面预览的 ID 末尾为 `-chart` |
| `artifacts/evidence/<ID>/` | report.json、谱面和叠加截图。报告包含关键时刻、逐参数最大帧差、帧间接触列表及动作摘要 |
| `artifacts/SLIDES*.csv` | 每行是一条计分滑轨，含击打、起划和收尾用手、启动时间、错位量、交点换手时间及轨迹误差 |
| `artifacts/videos/<ID>.mp4` | 带 AAC 音轨的 H.264 视频，跟随音源时长。片段默认增加 -clip 后缀。大文件不入库 |
| `artifacts/media/`、`artifacts/*.chart.json` | 可再生的输入副本与共享时间线，不入库 |
| `tmp/` | 模型采样缓存、本地播放清单、运行时原始掌心值及每个音符的判定明细 `<ID>.contacts.json`，不入库 |

### 全库 5 秒抽查

```sh
uv run python scripts/check-bundles.py --focus scripts/bundle-focus.json -j 3 --keep-cache --verify
```

该命令扫描 `maimai-assets/` 下所有 `.adx` 和 `maimai-assets/adx/` 下的 ZIP，逐个难度生成整曲动作、回读手序并比对结果。优先围绕[复验时间点](scripts/bundle-focus.json)取样，其余选取最密集的四秒并留出前后余量。每份输出必须解码出含音轨的 300 帧，且画面没有空白或全程冻结。终端按完成顺序报告，`artifacts/videos/bundles/index.json` 保存样片位置、摘要与失败日志。去掉 `--keep-cache` 可在成功后清理分段缓存。各谱面的清单位于 `tmp/check-bundles/<ID>/`，与主预览清单分离。样片检查覆盖指定的五秒，加 `--verify` 会逐张运行 `maimai verify` 检查整曲，按曲目 ID、动作和时间线摘要匹配后将结果写入 `index.json` 的 `playback` 字段。

[v0.2.1 全库验收清单](docs/evidence/bundles.csv)覆盖本地 52 个 ADX 和 3 个 ZIP，共 227 张谱面、119,283 条记录。每段样片都解码出 300 个不同画面，共 68,100 帧。清单可从 `artifacts/videos/bundles/index.csv` 复现，列出视频、手序、动作和谱面摘要。仅检查样片时去掉 `--verify`，CSV 会省略整曲列。

整曲回放按动作、手序和谱面的 SHA-256 核对后汇总。共采样 7,823,294 次，检查 119,126 个触点，按当前自适应时钟和同组规则漏判为 0。最大时间误差 16.567 ms，341 个触点超过 8 ms。11471 D5 和 11692 D6 各有一组 25 点 TOUCH 阵，分别直接覆盖 16 点，另 9 点按同组规则计入。这 18 点的距离记录为超出 24 px 的标记值 25，不能计为直接命中。固定在 60 FPS 显示帧上检查时有 209 项偏差，要求手掌严格跟随谱面星星时钟时有 1,711 项偏差。三个 ZIP 在两套宁宁模型上另做整曲回放，每套 13 张谱面、8,623 个触点均无需同组补计。

## 透明剪辑素材

建议先试 **双 MP4**。两份同长、同帧、同原点的 H.264 文件在同一次渲染中生成。把 `-color.mp4` 放到新背景上，用 `-mask.mp4` 作为它的亮度蒙版，白色可见、黑色透明、灰色半透明，关闭反相。两条轨道一起剪切、变速或缩放。彩色轨保留未预乘的前景颜色，不能用带背景和信息栏的成片替代。支持 VP9 透明通道的剪辑软件也可以只导入一个 WebM。若出现不透明黑底，先用下方命令确认解码器是否读出 Alpha。

以《7 Wonders》最高难度的角色层为例，[600 帧试算](docs/evidence/7-wonders-d5-v2/alpha-model-estimate.json)预计整曲双 MP4 合计约 323 MiB，WebM 约 347 MiB。[2 秒样片解码](docs/evidence/7-wonders-d5-v2/alpha-model-clip-check.json)中，两者的半透明像素平均绝对误差分别为 2.90 和 3.74（共 255 级）。整曲容量是估算值。仅保留短样片，完整透明素材按需导出。

三个图层都保持 1920×1080、60 FPS 和相同的时间原点，均无音轨、封面、统计栏和掌心标记。`model` 仅角色，`chart` 仅判定环和音符，`overlay` 同时保留角色和谱面。后期需要独立调节音符亮度时，可将 chart 放在 model 上方。完整导出从 0 秒开始，与 `artifacts/media/<曲目>/track.mp3` 对齐。示例片段取自原声第 22 至 24 秒。

![原始 RGBA、VP9 Alpha 与双 MP4 复合对照](docs/evidence/7-wonders-d5-v2/alpha-model-clip-check.jpg)

[角色与谱面合层对照](docs/evidence/7-wonders-d5-v2/alpha-overlay-clip-check.jpg) · [独立谱面对照](docs/evidence/7-wonders-d5-v2/alpha-chart-clip-check.jpg)

```sh
# 先估算两种方案的容量，只保留报告
uv run maimai alpha 7-wonders-d5-v2 --estimate

# 整首角色层，默认生成彩色和蒙版两份 MP4
uv run maimai alpha 7-wonders-d5-v2

# 只要 WebM，或一次生成两种格式
uv run maimai alpha 7-wonders-d5-v2 --format webm
uv run maimai alpha 7-wonders-d5-v2 --format both

# 只生成谱面层，可用 -o 指定无扩展名的路径前缀
uv run maimai alpha 7-wonders-d5-v2 --layer chart -o artifacts/videos/notes

# 复现样片和解码对照
for layer in model overlay chart; do
  uv run maimai alpha 7-wonders-d5-v2 --layer "$layer" --format both --start 22 --seconds 2
  node scripts/check-alpha.mjs 7-wonders-d5-v2 "$layer" --clip
done

# 三首完整角色层及解码复验
for song in 7-wonders-d5-v2 tsunagite-d6-v2 umiyuri-d5-v2; do
  uv run maimai alpha "$song" --format both
  node scripts/check-alpha.mjs "$song" model
done
```

每个图层用 `artifacts/videos/<ID>-<图层>` 作为默认前缀，片段追加 `-clip`；使用 `--native` 时前缀改为 `<ID>-native-<图层>`，`video` 输出 `<ID>-native.mp4`，`audit` 读取同名文件。`--format` 可选 `mp4-pair`、`webm` 或 `both`。输出后缀是 `.webm` 或 `-color.mp4` 和 `-mask.mp4`。大文件默认不入库。默认路径的容量、帧数与时间戳报告位于 `artifacts/evidence/<ID>/alpha-<图层>*.json`（native 为 `alpha-native-<图层>*.json`）。整曲默认按 15 秒分段，重跑时复用通过校验的分段。合并时同时需要分段及成片的空间，建议空闲空间至少是预计成片的 2.5 倍。成功后自动清理本次使用的分段，`--keep-cache` 可保留。剪辑软件的缓存、代理与音频另计。

### 编码与核验

从 WebGL 透明帧和独立谱面画布直接生成 8 位 RGBA，彩色分量转换到 BT.709 视频范围。WebM 用 libvpx-vp9、CRF 32、yuva420p，双 MP4 用 libx264、yuv420p，彩色 CRF 17、蒙版 CRF 10。两种编码均有损，4:2:0 色度抽样对发丝、细线有影响。蒙版由原图 Alpha 单独提取并映射到视频电平，合成时还原为全范围。ffprobe 有时仅显示 yuv420p，可用 libvpx-vp9 强制解出透明通道。

```sh
# 从 WebM 抽出一帧透明度
ffmpeg -c:v libvpx-vp9 -i artifacts/videos/7-wonders-d5-v2-model-clip.webm \
  -vf alphaextract -frames:v 1 -y tmp/opacity.png

# 从双 MP4 还原一帧透明 PNG
ffmpeg -i artifacts/videos/7-wonders-d5-v2-model-clip-color.mp4 \
  -i artifacts/videos/7-wonders-d5-v2-model-clip-mask.mp4 \
  -filter_complex '[1:v]scale=in_range=tv:out_range=pc,format=gray[a];[0:v]format=rgba[rgb];[rgb][a]alphamerge' \
  -frames:v 1 -y tmp/foreground.png
```

`--estimate` 在曲长的 10%、30%、50%、70%、90% 附近各取 120 帧连续编码，按帧数外推。短于 10 秒则使用全部帧。实际大小受动作密度和关键帧影响。`check-alpha.mjs` 同样接受 `--native` 与 `--clip`，用 ffmpeg 全片解码并计数，再用实际 Chrome 视频解码器抽取首尾、中间和首个分段边界附近的帧，与相同时刻的 WebGL 原图比较。报告的 `partial_alpha_mae` 是原图透明度严格介于 0 与 255 的像素上的平均绝对误差。`visible_rgb_mae_over_black_and_white` 是原图可见区域在黑白两种背景上合成后的 RGB 平均绝对误差。各项均按 0 至 255 计算。抽样结果只说明当前编码、素材与解码器的表现。

## MP4 导出与复核

`video` 和 `alpha` 共用分段导出器。每段独立启动一个 Chromium 和一个 ffmpeg。默认按可用 CPU 选择 1 或 2 路，每段 15 秒（900 帧）。可用 `-j 1` 串行，或用 `--jobs` 和 `--chunk-seconds` 传入正整数。每多一路都要多装载一份模型和纹理，内存紧张时优先降低并发数。

```sh
uv run maimai video 7-wonders-d5-v2 -j 2 --chunk-seconds 10
uv run maimai alpha 7-wonders-d5-v2 --format both -j 2 --progress plain 2>tmp/export.log
# 在另一个终端查看上面命令的进度
tail -f tmp/export.log
```

进度写到标准错误。默认在交互终端刷新同一行，重定向时逐行记录。可用 `--progress plain` 强制逐行输出，`--progress off` 关闭进度。状态包含全片已处理帧数、已校验分段数、活跃任务数、缓存复用数、平均处理帧率和预计剩余时间。最后一步单独显示合并与验证状态。试算使用独立的采样窗口。

所有分段以 `--start + 全局帧号 / 60` 定位。每段核对帧数和时间戳后写入 `artifacts/tmp/`。中断后可重跑相同命令，已完成且输入内容一致的分段会复用。可调整并发数续跑，改变分段时长、时间范围、原生视图、素材或渲染代码会切换缓存。最后按原帧序拼接并一次性编码整条音轨。通过检查后自动回收本次分段，使用 `--keep-cache` 可保留。`audit` 会解码整片并检查帧时间戳，在音轨三个区段分别选取能量较高的 125 ms 窗口，用 6 kHz 单声道波形在 ±50 ms 内搜索相关性最大的偏移。

`scripts/check-video.mjs` 用解码帧号抽查首尾、每段前后、星头等待与启动前后、最快移动、代表性扫圈或交互，另查七组纵连的全部 41 击、双弧交点及 4、5 键。对触摸接短弧（谱面划动时间小于 100 ms）的段落，从触摸前 50 ms 到终点后 50 ms 逐帧核对。在中心 1152×1080 区域缩小一半，单独渲染相同时刻的角色和谱面，只比较 Alpha 至少为 253 的前景。按 0 至 255 计算 RGB 平均绝对误差，全前景须小于 13。另按原图 112 px 半径测量掌心区域和两侧肘部，左右肘分开测量，各局部误差须小于 18。若相邻展示帧的掌心移动达到 36 px，另要求同帧的手部误差比相邻帧低。`pictures.json` 保存每次比较和文件摘要。

[七点扫键时刻图](docs/evidence/7-wonders-d5-v2/contacts.jpg)和[五点扫键时刻图](docs/evidence/tsunagite-d6-v2/contacts.jpg)按真实命中时间重新渲染，可用上面的 `node scripts/sweeps.mjs` 在 verify 后重建。

## 时间与几何

`live2d_maimai.backend.chart` 把 `&first` 解释为相对解码后音频起点的秒数。每个逗号前应用当前 BPM 和细分，每格为 `240 / BPM / N` 秒。空格位延长时间，`{#秒数}` 可指定固定格长。音频时长按 ffprobe 解码帧的样本数计算，浏览器以 `audio.currentTime` 驱动，导出按 `帧号 / 60` 取样。视频编码速度不参与时间计算。

支持 tap、hold、touch、touch-hold、星头、滑轨、零时长保持、斜线同时押、连写数字、each、break、EX 和烟花。普通滑轨的原谱时钟等待一拍后启动，显式支持分数时长、秒数、独立 BPM 和 `[等待##移动]`。共头分支只发一个星头。连滑仅末段标时长时按总弧长分配，各段分别标时长时保留每段时长。弧线、切线和折线都由 Python 生成带时间的折线，页面和验收器不各自重建几何。记法参考 [simai 谱面格式](https://w.atwiki.jp/simai/pages/1002.html)。

归一化坐标右为正 x，下为正 y，1 号在正上方顺时针 22.5°，余下每键转 45°。C 居中，A/B 对齐按钮，D/E 逆时针错开 22.5°。A、B、D、E 半径分别为判定环的 410/480、220/480、440/480、310/480。轨迹支持 `- < > ^ v V p q pp qq s z w`。传感器和轨迹几何对照 [MaiMuriDX 传感器](https://github.com/Minepig/MaiMuriDX/blob/master/core.py) 与 [滑轨资料](https://github.com/Minepig/MaiMuriDX/blob/master/slides.py)。这些是工具内可复算的预览坐标，未连接街机判定器。

## 生成与模型绑定

### 机台视角

默认预设为 `v2_15nene_unit`，入口为 `public/models/15nene/v2_15nene_unit/v2_15nene_unit.model3.json`。工具直接加载 moc3、贴图和生成的 motion3。镜头从机台朝向玩家。角色右手 R 在画面左侧，左手 L 在右侧，双掌朝向镜头。

**v0.2.1 取景**　按身高 1.6 m、机台圆心离地 1.2 m、每米 1,360 px 估算。1920×1080 画布上的圆心为 (960, 598)，默认半径 23 cm，即 `radius: 312.8`。判定环顶点 y = 285.2，底点 y = 910.8。站立时头顶约 y = 54，推算地面在画面外 y = 2,230。模型没有可测量的完整脚底。原 25 cm 比例可用 `radius: 340` 恢复。改变半径或手部倍率后需重新生成动作和验收。

两套宁宁的躯干投影为 `(960 + 1650x, 804 - 1650y)`，触屏手套使用 `hand_scale: 1732.5`。手掌随离屏深度整体缩放，小臂投影缩短时手掌长度保持不变。[camera.js](live2d_maimai/frontend/camera.js) 使用 Cubism 顶点、模型绑定和动作曲线。unit 的肘、腕投影在生成阶段写入参数，播放时不读取谱面目标重新解算。非 unit 旧绑定仍有兼容路径。

**原生视角**　`video --native` 仅对整个模型统一取景。它与机台版使用同一份标准动作。原生判定环半径 204 px，圆心在中指模式为 (960, 831)，掌心模式为 (960, 702)。`Config.for_rig` 按 `radius / 204` 换算控制点。例如默认宁宁的中指坐标映射为 `(960 + 2530x, 556.6 - 2530y)`。保留原点小数可避免视角切换产生偏差。原生关节透视的单独重构留待后续。

**兼容性**　动作是标准 Cubism Version 3 参数曲线，参数 ID 来自目标模型。元数据为 60 FPS、`Loop: false`、淡入淡出均为零。缓动和扫键在生成时计算，烘焙为线性段，帧间关键点保留小数时间。`v2_15nene_unit`、`15nene_unit` 和 `v2_14emu_unit` 的原生 unit 路径输出 `ParamArm3/4/5`、`ParamArm7/8/9` 及手型/手指曲线；第三方播放器可按标准参数播放原生模型，复现机台比例、腕角和判定位置需要同时移植相机投影及 `Arm3–5`、`Arm7–9` 的解释。未匹配 unit 预设的模型沿用两轴 `Arm` 路径，`ParamArm7` 存掌腕偏角。外部淡入和物理控制若写入相同参数，也会改变姿势。

### 标定与求解

1. 采用掌心朝向机台的 I 手型，关闭 A 手型，`ParamArmR6` 和 `ParamArmL6` 设为 1，标定基准第三轴取 32。V2 宁宁使用 `ArtMesh243` 与 `ArtMesh250`，原版左掌为 `ArtMesh274`。85 顶点手套从 0 计数，掌心顶点 80，中指指腹顶点 58，由 `arms` 配置。切换触点时让控制点在这两个实测顶点之间连续过渡。
2. 通过 Chrome 和 Cubism Core 加载 moc3，实测每臂 47×51 个关节组合：第一轴取 −55 至 60，第二轴取 0 至 50，按模型实际参数范围裁剪；V2 第一轴的有效下限为 −50。两轴 `Arm` 路径的网格反解从最近的实测姿态出发，用 4×4 三次插值（极小自定义网格回退双线性）和受限牛顿迭代拟合。`v2_15nene_unit`、`15nene_unit` 与 `v2_14emu_unit` 另由 `core.js` 的 `measureUnit` 测得五轴骨架，生成时使用 `UnitArm` 闭合反解：`ParamArm3` 为腕屈曲，`ParamArm4/5` 为肘部伸缩，`ParamArm7` 为小臂投影长度标度（0–10），`ParamArm8` 为小臂画面朝向，`ParamArm9` 为离面距离。模型、绑定、Core 或标定代码摘要变化会使缓存失效。
3. `probe` 检查每只手 8 个按键、33 个触摸点和整圆 360 个方位。`probe --all-models` 遍历当前模型所在父目录下的同级换装（默认配置为 `public/models/15nene` 的 14 套 15nene 换装）并写入 `artifacts/evidence/reachability.json`；`probe --all-presets` 遍历配置中带路径的预设并写入 `artifacts/evidence/presets.json`。该检查只测定点可达性，整曲连续性和遮挡要用 `verify` 另测。
4. 其他模型在 `arm_profiles` 中配置模型路径、输出后缀、取景、左右臂绑定和可选检查标注。相机依赖 15nene 的肩、肘、腕结构。若 Arm7 或 Arm8 的范围不兼容，关闭附加转腕通道。对 Arm8 为 ±1 的模型按量程换算，缺少 Arm9 时保留转腕并停用离面动作。缺少可用身体参数时关闭联动。异构模型可先设置 `cabinet: null`，重新标定平面投影和判定环，再执行 `probe`。仅传入模型路径无法确定任意模型的掌心语义。

### 触点选择

仓库配置默认使用 `button_contact: middle`。TAP、星头和普通 HOLD 用中指指腹中心。TOUCH、TOUCH-HOLD 和滑动可用整掌，宽阵会张开手指，双滑靠近时适当收拢。两种模式都保留掌心朝向机台的 I 手型。可查看[两手触键与触屏的实测对照](docs/evidence/7-wonders-d5-v2/grip.png)。将配置改为 `palm` 可恢复全掌心按键。旧配置未指定此字段、模型缺少有效指腹标定时使用掌心。

```sh
uv run maimai generate 'maimai-assets/adx/[DX] 7 Wonders.zip' -d 5 --button-contact middle
uv run maimai verify 7-wonders-d5-v2
uv run maimai probe --button-contact palm
```

`generate`、`batch` 和 `probe` 接受 `--button-contact middle|palm`。同一模型、同一难度沿用原有 ID，切换触点后重新生成会替换该 ID 的本地输出。两版对照时先另存动作。

## 手序与动作

用 `uv run maimai plan "maimai-assets/adx/[DX] 7 Wonders.zip" -o tmp/plan.json` 只拆谱。生成时支持 `--plan-in` 导入完整或局部手序，`--plan-out` 导出实际处理。自动模式默认最多尝试 3 次，指定手序后遇到冲突直接定位到音符。详见[手序 JSON、局部修改示例与冲突处理](docs/HANDPLAN.md)。

### 拍点、交互与扫键

默认尽量让一只手扫完整圈。同向扫连续出现时，优先在两段之间换手。用 `maimai plan`、`generate`、`batch` 或 `scripts/render-videos.py` 的 `--prefer-paging` 可以改为偏向左右分区，`--no-prefer-paging` 恢复整段扫。两种偏好都允许在占手冲突时改道，手动指定的左右手优先。

起手先根据首拍后 3 帧时屏幕上可见的音符选择，再结合全曲占手情况复核。预览流速会影响能提前看见的音符。例如《Our Wrenally》默认流速下，用画面左侧的 R 手起按 8 键 HOLD。

按时刻分组，枚举手序、同押分配和扫键顺序。依据距离、速度、上方转肩、跨侧及两手靠近程度，保留代价最低的 12 个候选状态，再回溯全曲。原始音符逐个保留。可以用掌面覆盖附近的多个感应区，沿轨 TOUCH 也可归给正在划轨的手。滑轨默认由一只手完成。重合轨可共划，同步镜像或对向轨可在公共折点换手，长轨可离屏休息或由另一手从断点接力。处理段和离屏区间见手序的 `info.passes`。

连续单击或星头两两相隔不超过 140 ms、方向明显折返时，优先让双手交替。A–B–A 回击有更高权重。最后一拍可以是长按起点，例如《エンジェル ドリーム》2 秒的 `6,5,6h[8:1]` 用 R、L、R。验收中的 `trills` 统计起止同键的快速回击，`direction_changes` 还包含起止不同键的快速折返。两者都从实际手序统计。[两组快速交互](docs/evidence/7-wonders-d5-v2/trill.jpg)中的手序和掌心坐标来自回放。

扫键在谱面时刻前后各 16.567 ms 内安排，距离近的两点优先控制在 ±7.9 ms。优先让命中能在相邻显示帧上看见，同时保留真正的帧间关键点。[七点扫键](docs/evidence/7-wonders-d5-v2/contacts.jpg)和[五点扫键](docs/evidence/tsunagite-d6-v2/contacts.jpg)按实际命中时间重新渲染。[WiFi](docs/evidence/7-wonders-d5-v2/fan.jpg) 从同一点展开，两只手分别划完两侧，中线只作视觉展示和额外误差诊断。

**分开击打和同向连扫**　相邻外键沿同一方向前进时，间隔在 80 ms 内可保持接近匀速。80–160 ms 逐步增加减速、回收和再次发力的幅度。达到两倍阈值时，每个按键独立停稳。《ウミユリ海底譚》最高难度的慢速相邻键按独立击打处理。

| `movement` 设置 | 默认值 | 作用 |
| --- | ---: | --- |
| `prefer_paging` | false | 倾向在大圈中途按左右分区换手，默认优先保持整段扫键 |
| `sweep_interval_ms` | 80 | 相邻键保持连续扫动的最长间隔 |
| `jack_interval_ms` | 93.8 | 同键高速纵连改用内外键双手交替的最长间隔 |
| `alternation_interval_ms` | 140 | 连续折返倾向双手交替的最长间隔 |
| `axis_alignment` | 1.0 | 顺着持续的斜向双手分布调整身体中轴 |
| `shoulder_follow` | 1.0 | 双肩随转向、低位按键和单侧发力移动 |
| `hair_swing` | 1.0 | 头发的惯性响应 |
| `accessory_swing` | 1.0 | 头饰、衣摆和蝴蝶结的惯性响应 |
| `anticipation` | 1.35 | 击打前摆臂、离键和身体蓄力增益 |
| `follow_through` | 1.28 | 击打后收势、手指回弹和转腰增益 |

前三项按毫秒计算，修改后建议重新拆谱。其余增益均可在 0–2 之间调整，方便用 `--plan-in` 固定分手做对比。关节可达性和避让仍会限制实际幅度。

unit 预设在选择展示帧时还会估算按键前后的移动速度。连续外圈击打的速度超过每帧 0.35 个半径时，避开会让掌心多停一帧的位置。击打时间和目标保持锁定，只有接触之间的过渡可变。[扫圈数据](docs/evidence/v2-roll-comparison.json)保留了 111.5 秒前后的连续七帧位移与逐帧回放对照。

### 内外键纵连

同键独立击打连续至少 4 次、每拍间隔不超过 93.8 ms 时，分到同一外键和同号 A 区轮流打。160 BPM 的十六分音符间隔为 93.75 ms。末拍落内屏，为随后外圈扫键留出准备时间。外键拍上的星头可以桥接。其他音符、保持或滑轨占手时结束这一组。若是已有交互临时收拢到同键再分开，可以保持原来双手的节奏在外键交替。谱面 TAP 记号不变，`jack_pads` 保存实际落点与指定手别。验收从原谱重新推导两者。

《系ぎて》Re:MASTER 共六组四连和一组 17 连。17 连间隔 42.23 ms，角色右手击打 A1 共 9 次，左手击打外键 1 共 8 次。两处中心在同一射线上，半径分别为 267.18 和 312.8 px。两次同手接触之间，手部沿正弦平方曲线撤回再按下，另一手接触时到达最高点。叠加层仅在靠近真实击打时刻且指定触点进入 24 px 时显示按压光圈。

《KHYMΞXΛ》D5 的 17 连从 94.9091 秒开始，间隔 68.18 ms。角色右手打内屏 A1，左手打外键 1，最后一拍在 96.0000 秒回到 A1。

### 星星启动与错位

**星头击打、谱面启动、手实际起划是三个时刻。** 星头按原拍击打。等待结束后，星星才沿原轨迹运动。手可在启动后稍晚起划，仍应在原终点时刻完成。两种预览的星星始终遵循同一条原谱时间线。

- `star_clock: chart` 使用解析器给出的启动时间。普通滑轨默认等待星头所在 BPM 的一拍（`60 / BPM` 秒）。`[160#2:1]` 采用独立的 160 BPM，等 375 ms，再划 750 ms。`[#0.8]` 用当前 BPM 等一拍，再划 0.8 秒。`[0.8721##0.1689]` 则明确给出等待和划动的秒数，`[0##0.3]` 表示立即启动。共头分支分别计时，连滑只在首段前等待一次。参见 [simai 的 SLIDE 时长说明](https://w.atwiki.jp/simai/pages/1003.html)。
- 共享时间线中，`head` 是星头时刻，`wait_time` 和 `slide_time` 分别是等待秒数和移动秒数。`path[0][0]` 是谱面启动时刻，等于 `head + wait_time`。从星头击打到这一刻，预览中的星星停在起点，轨迹保留完整。配置项 `star_clock` 仅接受 `chart`。
- 同一只手击打星头并接着划动时，若中间没有任务且间隔不超过 1.2 秒，掌心留在原键上方。用第九轴向后抬掌，再在实际起划时落回机台，避免向圆心弹回的动作看起来像提前起划。等待期间可以穿插其他击打、划上一条滑轨或换手。长空档可回框。
- `slide_mode: adaptive` 在滑轨与其他击打竞争时选择实际起划时刻，保留转角、顺序和终点时刻，耦合轨迹同步出发。从动作条目切换到独立谱面时保留手序中的划动进度，换手离屏和长星休息期间暂停消线。星星始终按谱面运动。单独运行 `maimai chart` 没有手序，轨道随星星进度消失。[《系ぎて》错位示例](docs/evidence/tsunagite-d6-v2/late-slide.jpg)中 136.2579 s 击打星头，星星在 136.5958 s 启动。穿插交互后于 138.9606 s 起划，139.2985 s 收尾。
- 如需手掌逐时贴合星星，在配置副本中设 `slide_mode: follow` 后重新生成。`verify --strict-slides` 只检查已有动作。

`maimai report` 会从实测记录生成 Markdown 验收入口和 CSV。以 `_s` 结尾的时刻单位是秒，`_ms` 表示毫秒。`head_s` 是谱面星头拍点，`tap_s` 是实际击打时刻，`guide_start_s` 是星星启动时刻，`stroke_start_s` 是手起划时刻。后两者的差值记在 `delay_ms`，两者都在 `end_s` 收尾。`tap_hand` 与 `stroke_hand` 分开记录，共头轨迹可换手。`end_hand` 记录收尾用手，`handoff_s` 仅在严格共点换手时有值，`passes` 记录分段触屏区间，`handoffs` 列出分支交换时刻。WiFi 两侧以 `lane=-1` 和 `lane=1` 各列一行。

[双滑起划的四个时刻](docs/evidence/7-wonders-d5-v2/clock.jpg)展示了《7 Wonders》58.750 秒的同押。按原谱时钟起划时，右手要在一帧内从中心到达 5 键，超过相邻按键的弦长。`slide_mode: adaptive` 允许两条滑轨同时晚起 40 ms，使右手分两帧移动，仍在 58.9286 秒到达尾点。《系ぎて》Re:MASTER 中，按原谱起划时有 53 组左右交替，允许错位后 72 组全部交替。指标见[逐谱对照](artifacts/RESULTS.md#起划时间对照)。

**一笔画**　前一条单轨的尾点与下一条的星头或起划点同位同时，优先让划轨手连续处理，另一手可跨侧打星头、TAP 或 TOUCH。《インドア系ならトラックメイカー》D5 有 12 组，共 66 个接点，全部同手。[91.875–95.156 秒的七条滑轨](artifacts/videos/11358-chain-v2.mp4)均由 R 连划，L 处理后续星头与 TOUCH。D4 同一时段是两条同时起划、同键收尾的长轨，分别记录两手的 `passes`。

**消轨**　有动作的条目按手序记录连续划动与停划的时段。叠加预览还会采样另一只触屏手的实际掌面，按路径顺序检查已启动轨道的下一段，允许提前擦去一部分。中断和接力期间保留已经划过的部分，从原断点继续。触摸点之间不跳区，整条被无关动作提前清完会在验收时报告。引导星独立跟随原谱时钟。

**拍划**　上一拍击打星头后，同一个键上恰好还有一次 TAP 与起划重合时，手在等待期间抬起，在第二次按下的同一拍顺势划出。两次击打和整条轨道分别验收。没有新击打且中间没有其他操作的同手短等待仍留在原位。

### 从触摸进入滑轨

- 触摸恰在星星启动时出现时，若一只手足以处理零散触摸，另一只手可按原时钟划动。两条弧线都要从 A 区衔接时，按触摸到屏幕外圈的距离、可用速度和下一张显示帧分配时间。碰到 D、A 连续触摸，按实际路程分配 D 到 A 和 A 到起点的过渡时间。
- 《系ぎて》Re:MASTER 纵连前的 10 条短弧，每条谱面时长为 84.46 ms，实划 65.70–71.96 ms。快弧先在空中收掌，经过触摸后由径向转到切向。超短外弧在起步的前 5% 时间内加速，按累计路程反求原折点时刻，随后匀速。终点后沿切线收势，再回到下一拍。原速下全段相邻帧移动距离变化峰值为 105.9 px，掌心加速度峰值为 145.3 px/帧²，肘部为 153.9 px/帧²，中段最大单帧移动为 205.4 px。以上只改变手的划动节奏，星星图标仍按谱面匀速走完。
- 49.77 秒的两条镜像长弧有相同的起止时刻，且在圆周上有唯一的同步公共折点。两只手沿各自所在的一侧上划，在 50.4589 秒到达顶点，再沿原侧接另一条弧返回。实划 1,334.0 ms，仅比星星晚 17.35 ms 起划。验收同时检查两条完整轨迹。只有位置与时间都重合时才能直接在交点换手。若需要离屏接力，另记两手各自的停划和续划时刻，并检查断点连续性。

- [《Myosotis》停划与接力](docs/evidence/myosotis-d5-v2/relay.jpg)中，12.7606–13.0333 秒轨道停在断点，只有引导星继续移动。开头多点 TOUCH 在掌面覆盖范围内优先使用自然的小臂朝向，必要时短扫。12.0333 秒 R 处理中心触摸，L 开始 `2>7`，随后从下半圈离屏换手。《化けの花》25.6667 秒，C 归到共头双滑中的 119 号分支，R 一次划过，L 处理另一条。
- 《封焔の135秒》18 秒的双环星星先在交点换手，然后于 19.128–19.439 秒离屏交换尾段。两手从对方留下的位置续划，19.8 秒各自到达终点，轨道图标照谱面时钟移动。

### 回框待机与避让

按每只手实际空闲的时间单独安排。超过 1.2 秒的空档，回框和离框各留 0.48 秒，用两段缓动让掌心在框上停稳。开场和收尾空闲时直接从停靠姿势开始或结束。判断手序的起始参考位置独立于待机位，换停靠点不改变击打分配。

- 默认停在判定半径外 18 px。角色右掌在画面左侧的 6–7 键中点 (629.2, 598)，左掌在画面右侧的 2–3 键中点 (1290.8, 598)。两个点到最近的 D 区触摸中心均约 44.07 px。待机时手肘下垂，掌心贴框，身体晃动由手臂补偿。
- 若另一只手将在停靠期间靠近到 0.37 个判定半径以内，优先试用同侧相邻框中点。两个都可行时选择来回路程较短的那个。整圈滑条经过所有候选点时，空闲手会短暂抬起，沿半径向外让出最多约 116 px，再回到原位。起止姿势固定在两侧，此时遇到冲突也用抬手避让。
- [《系ぎて》开头的避让](docs/evidence/tsunagite-d6-v2/rest.jpg)中，粉圈表示停靠点，黑点表示掌心。可在[预览中慢放](http://127.0.0.1:4173/?song=tsunagite-d6-v2&rate=0.25&t=5.6)。[《ウミユリ海底譚》45.5 秒](http://127.0.0.1:4173/?song=umiyuri-d5-v2&t=45.5)展示相邻中点停靠。

### 肩袖连接

V2 画面右侧对应角色左臂。上臂第一轴分别试转 +20 和 −25，按双向最大位移归组；肩盖 `ArtMesh32`、`ArtMesh20`、`ArtMesh343` 等与袖面按同组上臂变换处理。相机对同组肩盖与袖面应用同一上臂变换，保留原贴图、遮罩和绘制顺序。

[逐帧肩袖检查结果](docs/evidence/7-wonders-d5-v2/shoulders.json)在《7 Wonders》Master 的 9,193 帧中记录 0 帧肩盖与袖面分离；[分离对照数据](docs/evidence/7-wonders-d5-v2/shoulders-before.json)列出对应帧统计。分离判断只看两层纹理是否重叠，头发或另一只手遮住袖面时也可检查。左右以观众看到的方向为准，JSON 内的 R 和 L 仍按角色左右手命名。

![肩袖局部对照](docs/evidence/7-wonders-d5-v2/shoulder-pilot.jpg)

### 手掌与小臂

先锁定判定点，再求姿势。相机从网格在关节转动前后的变化估计肩、肘、腕的位置。原生 unit 路径的 `ParamArmR3/L3` 编码腕屈曲，目标限在 −9° 至 +3°；`ParamArmR4/L4`、`ParamArmR5/L5` 驱动肘部伸缩，`ParamArmR7/L7` 存小臂投影长度标度（0–10），`ParamArmR8/L8` 编码小臂画面朝向，`ParamArmR9/L9` 控制离开机台的距离。未匹配 unit 预设的两轴 `Arm` 路径仍以 `ParamArmR7/L7` 存掌腕偏角。左右臂在镜像坐标系求解。

小臂朝向和相对腕角分别用半宽 6 帧和 10 帧的升余弦窗口平滑。中指模式先锁定触点，再用完整手套尺寸反推手腕。在肩部可达范围内沿时间轴预选小臂朝向，转向前后共同分担角度变化。小臂在画面上的投影下限取原长的 8.5%，掌心模式保留 4%。低处远够时提前转肘，按下方按键时让重心和同侧肩膀适当下沉。起止和长休止时垂肘。

三套 unit 预设的上臂长 430、小臂长 375、肩到机台深度 470，均为相机像素尺度。两套宁宁的取景参数为 1650 / 804 / 1732.5，绘梦为 1678 / 789 / 1861。未匹配预设的模型沿用 396、350、370 的默认骨架长度与深度。中指模式通常按每帧 14.5° 的小臂转角预留活动范围，交叉起圈时可到 17.4°。两者为软限制，最终转角见逐谱回放报告。

[4、5 键投影](docs/evidence/umiyuri-d5-v2/low-keys.jpg)沿用三维定长骨架。按肩到掌心的位移和离面深度估计近乎垂直的大臂位置，再从手掌、手腕反推小臂朝向。靠近下方按键时逐渐收肘，让小臂更多地指向屏幕。为防止腕部方向翻转，解算时给肘至腕的画面投影保留长度，跨身够键时再增加横向余量。手掌每帧横移超过小臂全长的三分之一时，按超出的距离提前转动小臂，减轻触底换向时手肘的回摆。unit 预设的所有谱面均按同一套几何规则处理。

[腕角辅助线](docs/evidence/tsunagite-d6-v2/wrist.jpg)显示肩、肘、腕、掌心及实测夹角。较早版本的 [V2 分阶段回放对照](docs/evidence/v2-elbow-comparison.json)比较三首最高难度的 55,442 个单手姿势，肘部单帧位移 P95 为 38.33 px；[15nene_unit 腕角对照](docs/evidence/wrist-comparison.json)单独保存。接触对照数据见 [V2 接触对照](docs/evidence/contacts-comparison-v2.json) 与 [15nene_unit 接触对照](docs/evidence/contacts-comparison.json)。

### 过渡、重心和表情

[开关身体联动的三组对照](docs/evidence/tsunagite-d6-v2/posture.jpg)使用同一时刻、分别求解的动作。上排关闭身体与表情，下排启用联动。虚线交点是上排双肩中点，实心标记是当前双肩中点，圆环标记当前按键。三次实测横移约 −84、−4、+82 px，下移约 69、108、46 px。

- 顺向扫键共用 Hermite 曲线切线。孤立转场通过非对称时间映射缓入、缓出，接触后最多停留 54 ms，下一次击打前最多提前 18 ms 就位。回收时加快前半段，重复拍点间轻微回弹。只平滑自由帧，双手接近时在非判定区间让开。
- 身体以 30 Hz 计算，取当前时刻向前看 170 ms、前后各 430 ms 范围内的非滑轨击打，以升余弦加权。权重和除以 4.6 截断到 1，再按 0.16 权重平滑，作为谱面强度。左右重心控制 `ParamBodyAngleZ`，幅度不超过 6.3°。击打脉冲、强度与低处触点控制 `ParamPositionY`，较低的一只手还可触发额外下蹲。
- 对向整圈先转腰蓄力，双手展开时回正，尾段向另一侧转腰。两侧都以屈膝承重。《Latent Kingdom》D5 在 111.3–113.6 秒的两侧头部分别比回正时低 31.8 和 28.3 px。《Alea jacta est!》D6 的双 HOLD 延续到同位起手，R 守 3 键，L 守 7 键。115.97–116.99 秒按 480 Hz 检查，转腰约 −9.4° 至 +9.3°，两侧头部分别降低 30.9 和 28.2 px，两条小臂中心线投影至少相隔 85.0 px。
- 超过半圈的单手扫由肩膀带动，髋部向反方向补偿。多圈连续扫只做一次主要重心转移。[《系ぎて》起圈的 16 帧](docs/evidence/tsunagite-d6-v2/entry.jpg)展示了从直径滑轨转入双扫的过程。画面左侧的 R 手接滑轨，沿外键从 5 经 6、7、8 到 1 键 HOLD。身体重心向 R 侧移动，屈肘下沉，松手后沿框外收回。
- 当双扫分成高位 HOLD 和绕圈时，绕圈手从第一组双押开始使用内屏同号 A 区。《系ぎて》142.001–142.987 秒的 33 个 TAP 由 L 连续扫完，三次在 8、2 键之间向内绕过 HOLD。内屏触点半径为外键的 410/480，默认取景下为 267.2 px。手序将触点写入 `info.pad`，例如 `1b` 对应 `A1`。谱面键号、音符外观、下落轨道和拍点保持原样。验收从原谱独立推导 A 区，保留 24 px 容差和外键中心偏差 `outer_only_px`。V2 实测这 33 个内屏击打的最大偏差为 0.059 px，距外键中心约 45.6 px，R 手在外键上的 HOLD 最大偏差为 0.035 px。
- 这段手序的[480 Hz 测量和逐帧图层检查](docs/evidence/tsunagite-d6-v2/entry.json)覆盖 141.25–143.10 秒。889 个采样时点上双臂中心线投影相交 0 次，小臂中心线最近 75.3 px。R、L 肘始终分别低于肩膀至少 34.5、147.1 px。按 60 FPS 在半分辨率下检查 112 帧，双手之间、两条前臂之间均无像素重叠。绕圈手仍会掠过对侧袖口和小臂，有 2 帧两侧的袖口与小臂投影相接。图层遮挡与空间碰撞分开记录。复测可用 `node scripts/check-clearance.mjs tsunagite-d6-v2 141.25 143.1 480 --layers`。`estimated_3d` 假设双肩等深，`turned_3d` 由上臂投影长度推算转肩深度，`forearms_3d` 不依赖肩深。

- 身体和手臂联动时，先反解实测的躯干变换，再解关节。接近关节极限时平滑降低额外下蹲。若侧向仍不可达，局部减小腰部倾角，重新检查双手。关闭 `cabinet.posture` 后需要重新生成动作，直接删除身体曲线会破坏配套补偿。
- 视线追随击打重心。表情按密度、节奏细分变化、双手协同负荷和手部移动量估计。四项相对权重由 `face.weights` 设置，默认依次为 0.46、0.24、0.16、0.14。平时以闭嘴微笑过渡，密集段收敛，放松时短暂展开。较大幅度的笑容至少相隔 `face.smile_gap_s` 秒，默认 8 秒。头发、头饰、衣摆和蝴蝶结通过阻尼弹簧跟随头部或胸口，首尾归位。可用 `expressions: false` 关闭表情与附属动作。

## 验收口径

`verify` 重新解析解包后的 maidata，核对共享时间线、动作元数据、曲线时序和参数范围。在 Chrome 中播放音频、运行 Cubism Core，使用 WebGL 2 按实时绘制顺序、贴图和遮罩渲染截图。手部位置取自送往 WebGL 的顶点缓冲区。判定时独立搜索可行的手序、共划组、滑轨起划时间和配对折点换手，再与预览消线轨迹交叉检查。

- 瞬时音符在 ±1 帧中检查谱面时刻、显示帧、手臂关键帧和其他采样时刻。选点优先级为：位置误差 ≤2 px 且时间完全一致的点；误差 ≤0.08 px 时取时间最近；误差 ≤0.5 px 时取时间最近；其余取位置最近再比时间。普通/驱动点合格阈值为 24 px、16.667 ms，8 ms 作为目标另报。
- 保持按 240 Hz、滑轨按 480 Hz 检查，另含首尾和所有折点。每段连续划动由同一只手完成。轨迹重合的滑轨可归为共划组由一只手完成（`shared`），同步镜像或对向配对轨道可在公共折点换手（`handoffs`），长星可离屏休息或换手，在断点续划（`passes`/`rest`）。位置按检查点统计，时间按计分接触统计，持续段锚定谱面首尾，错位滑轨单列起划延迟，在原终点时刻量取尾点误差。
- 宽 TOUCH 和分掌滑轨在 1080p WebGL 回放中按每只手的连续掌面测量。对每只手套不透明度至少为 50% 的像素单独求凸包，指缝计为有效，掌内误差记 0 px，掌外量到边界。左右掌之间的空隙保持空白。两手同时触屏时仍用原始像素交集检查重叠。普通点按、星头与 HOLD 按所选控制点验收。`control_px` 单列控制点误差。
- 同拍 B、D、E 各八点与中央 C 组成完整 25 点阵时，两掌完成规划扫动、每点有实测样本且至少 51% 传感器直接命中（`gap_px <=24` 且时间在 ±1 帧内）时，其余点以 `group_credited` 计入；覆盖不足则逐点按原阈值检查。启用掌面滑轨的自适应模式下，普通 HOLD 在拥挤处可使用尾段候补释放（最多最后 25%、上限 90 ms，`early_releases` 记录）：先检查原始全长，释放前须持续覆盖；TOUCH-HOLD 全程检查。
- `buttons` 从最终渲染顶点缓冲区复查两手按键覆盖及可见性。中指模式额外记录按键和触屏期间的 `palm_to_finger`，逐手比较放松态掌心到指腹的距离，允许 ±4% 的变化。这样能发现触点正确、手套却被压短的回归。
- `jacks` 按纵连分组逐击记录指定触点的误差、掌距和两次同手接触之间的回弹；纵连由 TAP 及位于外键拍点桥接的星头组成。在另一手的拍点上，上一手离上次落点须超过 24 px，有第九轴时还须离面超过 10 px。即使两个触点一直停在各自目标上，也不能通过这项检查。另以 `visible_at_60fps` 检查每击最近的 60 Hz 显示帧。各击须落在不同的帧，指定触点误差不超过 24 px，另一手在中间各拍也要达到相同的离键要求。`outer_only_misses` 另报只允许外键时会超界的次数。
- `low_reaches` 记录每次触及 4、5 键时大臂偏离竖直向下的角度和肘到腕的投影长度。计入 TAP、星头、长按起点及滑轨尾点，跨身与同侧分开。`touch_slides` 记录同拍触摸接滑的时长、速度倍率及起止前后各 50 ms 内的移动峰值。相邻帧移动距离之差只度量速率变化。另对掌心、肘部的屏幕坐标取二阶差分的长度，度量包含转向的加速度，单位为 px/帧²。
- `frame60_misses` 只计算固定显示帧。非整帧拍点的 ±1 帧窗口通常只有两张画面，能显示的不同接触数有限。`frame60_bounds` 用两手、24 px 容差、单帧移动上限和分离目标对的匹配计算保守下界。V2 共漏采 18 个，纯几何下界为 14 个。《系ぎて》Re:MASTER 中有四组五点同押，每组含一个孤立按键。它与其他点的距离都超过单帧移动上限加 48 px，如果要让这个按键在画面中命中，一只手就无法在同一时间窗内的另一帧兼顾余下的触摸点。保持按键可见时，漏采下界增至 18 个。这两项都不改变评分。
- `slide_timing` 按谱面等待时间和实际起划时刻统计。将拍划记入 `restrikes`，剔除中间占手的区间后，按 60 Hz 检查短等待 `hovers` 期间的掌心位置。直接从原包读取拍号细分和变速标记，用分数独立核算每个星头、启动和终点时刻，回归测试见 `tests/test_chart.py`。每套模型预设的 13 张谱面分别有 511 组滑轨、521 条计分轨迹和 531 条可见轨迹。WiFi 的中线只计入可见轨迹。
- `launches.json` 记录真实浏览器中星星图标和剩余轨迹的绘制坐标，独立按原始折线插值复算目标。抽查星头、等待中、启动前 1 ms、启动、途中和终点，再反向跳转到击打前 1 ms，检查星头图标的交接。遇到错位，另查等待手起划的中间时刻和起划时刻。启动前转角误差阈值为 0.000001 弧度，绘制坐标误差阈值为 0.01 px。这是画布变换的精度，和掌心误差分开计算。
- `follow_misses` 用原谱时钟检查所有计分轨迹，`wifi_middle_diagnostic` 保存额外中线数据。
- 对含双手第九轴的动作，`contact_lift_px` 另测离面距离。取动作文件中的参数绝对值乘以肩到机台深度的 14%，合格阈值 0.1 px。瞬时音符使用独立验收搜索到的击打时刻。保持和滑轨检查完整接触区间，分段线性曲线的最大偏差必在首尾或内部关键点出现。
- `rest` 从验收测得的用手和接触时间恢复空档。每段按第一个 60 Hz 采样确定唯一框中点，统计停稳帧误差、避让帧数、最近按键或触摸中心的距离以及双掌间距。肩袖检验将每个肩关节周围 240 × 240 px 的区域栅格化到 120 × 120 像素，要求每帧至少有一个像素的肩盖和袖面透明通道都达到 128/255。它检验这两块衣料的连接，其他穿模和遮挡仍需看图。
- 开启肘部稳定的模型在每个采样时刻检查肘部到机台的距离，负值即失败。每个 60 Hz 帧检查相邻帧差。最大参数变化不超过该参数全幅的 40%，触点移动不超过相邻两个按键的弦长（当前为 239.407 px）。相对腕角在所有采样点不超过 12°，单帧变化不超过 4°，手掌绝对朝向每帧转动不超过 35°。从 Core 判定点到绘制缓冲区的投影误差不超过 0.001 px。逐帧关闭表情与附加手臂通道后，掌心各轴坐标差不超过 0.1 px。
- 每份 `report.json` 以 `by_kind` 记录各类音符的误差，以 `outside_target` 列出超过 8 ms 的击打。报告还提供帧间接触、错位延迟、位置及时间分布、交互手序、共划/配对轨迹、接触状态、提前释放、组判记录、关节峰值和截图时刻。`report` 仅汇总动作及本地时间线摘要匹配的记录。离散抽样不能证明每个连续时刻都合格，极密扫键和两手重叠仍需参考画面。结果为工具内部评测，未接入街机判定器。

## 视频引用说明

本文档中引用的整曲与样片视频（`artifacts/videos/*.mp4`、`artifacts/videos/*.webm` 等）体积较大，不随仓库分发，`.gitignore` 默认忽略 `artifacts/videos/`，其链接仅在本地已生成对应视频时有效。如需在 `README.md` 中保留可点击的视频引用，可选择以下方式之一：

1. **压缩后放到 `docs/`**：裁剪或降低码率后放入 `docs/`（例如 `docs/evidence/`），并把 README 中的链接改为 `docs/` 路径；
2. **使用视频网站外链**：将视频上传到视频网站后，在 README 中改用外链地址；
3. **移除引用**：删除 README 中的视频链接，改为提示读者按上述命令在本地生成后查看。

图片、JSON 等静态证据素材已复制到 `docs/evidence/`，并在 README 中直接引用 `docs/` 路径。

## LICENSE和素材声明

程序本体[MIT](LICENSE)。

仓库内托管的素材（包括Live2D模型、运行时）的权利归版权所属者所有，本项目仅用于个人学习目的，不得用于任何商业目的或盈利行为。
