# 切换同族 Live2D 模型

在仓库根目录执行命令。日常切换只需要选择预设。每套衣装单独生成动作与手序，使用对应的曲目 ID 播放。R、L 始终按角色本人区分，在机台视角下，R 的待机位在画面左侧。

## 已配置的预设

| 预设 | 模型目录（相对 `public/`） | 动作后缀 | 右掌 / 左掌 | 身体倍率 / 原点 Y / 掌面倍率 |
| --- | --- | --- | --- | --- |
| `v2_15nene_unit`（默认） | `models/15nene/v2_15nene_unit` | `-v2` | ArtMesh243 / ArtMesh250 | 1650 / 804 / 1732.5 |
| `15nene_unit` | `models/15nene/15nene_unit` | 无 | ArtMesh243 / ArtMesh274 | 1650 / 804 / 1732.5 |
| `v2_14emu_unit` | `ref-models/14emu/v2_14emu_unit` | `-emu-v2` | ArtMesh243 / ArtMesh250 | 1678 / 789 / 1861 |

```sh
uv run maimai presets
uv run maimai probe --model v2_14emu_unit
uv run maimai generate 'maimai-assets/adx/[DX] 7 Wonders.zip' -d 5 --model v2_14emu_unit
uv run maimai verify 7-wonders-d5-emu-v2
uv run maimai video 7-wonders-d5-emu-v2 --start 103 --seconds 5
```

在 [config/config.yml](../config/config.yml) 的顶层设置 `model: v2_14emu_unit` 可持久切换。临时指定 `--model` 时也能传入模型目录或具体的 `.model3.json`。有多个入口文件时请指定文件。预设按实际路径匹配，另一个目录下的同名换装需要单独登记。

`uv run maimai probe --all-presets` 会把取样结果写入 `artifacts/evidence/presets.json`。[本次三套预设的测量值](evidence/presets.json)来自 Cubism Core，每套各 802 个定点，包含双手的 8 个外键、33 个内屏传感器和 360 个圆周方位。三套的最大机台投影误差均小于 0.023 px。整曲判定、手臂遮挡和服装连接还需单独回放检查。本轮动作调校以第一套的机台视角为准。

## 掌心与中指

默认 `button_contact: middle` 只在点按、星头和普通 HOLD 接触时固定中指指腹中心。也可用 `--button-contact palm` 让按键固定掌心。预设中的 `arms` 依次为角色 R 和 L，当前手套各有 85 个顶点，`vertex: 80` 对应掌心，`middle_vertex: 58` 对应中指指腹。这两个索引都从零开始。替换不同拓扑的手套要分别确认网格 ID、顶点数、手心方向和这两个顶点的位置。没有指腹标定时省略 `middle_vertex`，生成器将回退到掌心。

`ParamHandRI/LI` 选择朝向镜头的张掌手型。`ParamFingerR/L` 改变手指间距，进入按键时向收拢方向过渡，宽 TOUCH 和多轨划动可重新展开。用 `node scripts/check-grip.mjs 7-wonders-d5-v2` 抽查机台视角下的掌纹、指距和触点，并检查 `report.json` 中的 `buttons.mode`、`buttons.hands[].vertex` 与 `palm_to_finger`。按键和触屏时，掌心至指腹长度相对放松态的变化应在 ±4% 内。

[手套实测截图](evidence/7-wonders-d5-v2/grip.png)中，上排是左右手按键，下排是 TOUCH。圆圈表示当前判定点。每帧的网格、坐标、参数值见[测量记录](evidence/7-wonders-d5-v2/grip.json)。

宁宁的机台视角圆心 (960, 598)，半径 312.8 px。原生视角使用 `native.radius: 204` 和 `native.middle_center_y: 831`。切回掌心触键时使用 `native.center_y: 702`。校准新预设时先测指腹、掌心的可达范围，再选圆心高度，最后检查肩肘与衣袖。原生几何与机台投影各自验收，标准播放器只读取原生曲线。

## 独立的衣装配置

保留主配置，用一份小 YAML 选择单个预设。例如把已有绘梦预设的测试输出单独命名。

```sh
mkdir -p tmp
printf '%s\n' 'preset: v2_14emu_unit' 'suffix: "-emu-alt"' > tmp/emu.yml
uv run maimai presets --model-config tmp/emu.yml
uv run maimai probe --model-config tmp/emu.yml
uv run maimai generate 'maimai-assets/adx/[DX] 7 Wonders.zip' -d 5 --model-config tmp/emu.yml
uv run maimai verify 7-wonders-d5-emu-alt
```

`plan`、`generate`、`batch` 和 `scripts/render-videos.py` 的人物模式都接受 `--model-config`。编辑手序前后应使用同一份模型配置。重复传入 `--model` 时，两者必须指向同一预设。覆盖现有预设时保留未提及的字段。每个顶层字段整体替换，例如修改 `face` 时要一并写出需要保留的表情控制值。

## 新增一套 unit 换装

先确认模型属于同一组骨骼和手型约定。把下例中的路径换成实际文件路径。相对路径从命令的工作目录解析，建议固定在项目根目录执行。

```yaml
preset: local_unit
extends: v2_15nene_unit
path: /path/to/local_unit/local_unit.model3.json
suffix: "-local"
framing:
  body_scale: 1650
  body_origin_y: 804
  hand_scale: 1732.5
```

1. `extends` 仅用于新增预设，沿用父预设的手臂长度、深度、原生判定面、袖子投影和掌面校准等几何字段。新预设需给出自己的 `path`。未指定 `framing`、`arms` 和 `face` 时使用全局设置。肩袖像素检查 `checks` 按衣装单独标注。新路径与已有路径不能重复，后缀须唯一，`-chart` 留给纯谱面。省略后缀会使用入口文件路径的摘要。
2. 用 `uv run maimai probe --model-config tmp/local.yml` 检查掌心网格、关节量程与最大误差。主配置中的 `arms` 左右各一项，顺序为 R、L。若候选掌网格发生变化，可把完整的两项复制到衣装 YAML，再按实际网格 ID 改写。选用张掌 I 手型后，每侧 `meshes` 里应恰有一个可见且顶点数等于 `vertices` 的网格。`vertex` 从 0 编号，三套现有预设都取 85 个顶点中的 80 号。换拓扑时需要重新核对顶点落在掌心，并检查手型切换后能否恢复。保留 `axes` 和 `fixed` 的完整绑定，核实参数范围。
3. 机台判定面用全局 `center`、`radius`。调整身高和取景时先看 `framing.body_scale` 与 `body_origin_y`，再校准 `hand_scale`。上臂长 `upper_length`、小臂长 `forearm_length`、肩到判定面的深度 `reach_depth` 用 1080p 下的像素表示。`touch_offset_px` 标定静止双点触摸时掌心参考点相对接触区中心向外、向上的偏移。双排连续宽扫时，前臂转动会改变掌面覆盖范围。`touch_sweep_offset_px` 可以独立标定这种圆弧，省略时沿用静止值。两组值按像素填写，左右自动镜像。`sleeve_drop` 是袖子轴向投影使用的上臂长度比例。先小范围测量，改动几何或取景后重新生成整曲。
4. 用新预设生成一张包含低位 4、5 键、高位交叉、长按和双滑的谱面。检查 `verify` 的触点误差、触屏间隙、腕角和逐帧变化。检查肩袖时，按衣装填写 `checks.shoulders`，左右各给出肩部和袖子两组网格。纯数字可简写为 ArtMesh 的编号，像 `ArtMesh` 这样的 ID 需完整填写。执行 `node scripts/check-shoulders.mjs 曲目ID`。若已标注袖口、遮罩、躯干和前景网格，可再运行 `node scripts/check-sleeves.mjs 曲目ID`。完整字段见 V2 宁宁预设。
5. 确认效果后可长期使用独立 YAML，也可把该配置展开至主配置 `arm_profiles` 下。主配置以预设名为键，直接写出几何字段，或使用已有 YAML 锚点 `<<: *unit_arm_geometry`。独立配置中的 `preset`、`extends` 由命令行加载器处理。

## 兼容范围和排查

- `Expected one visible palm mesh` 通常来自候选 ID、手型开关或顶点数不匹配。先核对张掌状态和可见性，再检查编号。只把文件夹改成基准模型的名字无法完成绑定。
- 如提示缺少 unit 关节，先检查左右臂的 `ParamArm1…5`、手指和肩部通道。具体 ID 带 R 或 L，例如 `ParamArmR1`。五轴解算和投影还需对应的参数范围和一致的伸缩语义，详见 [measureUnit](../live2d_maimai/frontend/core.js) 和 [Config.for_rig](../live2d_maimai/backend/config.py)。缺失离屏深度通道会限制抬手效果。任意异构模型的骨骼和手型不在同族预设的保证范围内。
- `probe` 能通过而实拍比例看起来不同，可分别检查普通机台模式和 `video --native`。两者读取同一份标准动作。机台视角用额外的投影显示半径 312.8 px 的判定环，原生画面用模型自身的变形，现有三套对应半径 204 px。第三方标准播放器只能直接复现原生变形，取景还取决于播放器设置。
- 标定缓存存放在 `tmp/`。模型二进制、绑定、标定逻辑或 Cubism Core 变化会重新标定。原始模型和纹理可保持只读。
