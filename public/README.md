# public 静态资源说明

本目录存放 Live2D 模型、动作数据与运行时库，供前端页面直接以静态资源方式引用。

## 目录与文件

| 路径 | 功能说明 |
| --- | --- |
| `models/15nene/` | 示例 Live2D 模型集合（角色 15nene / まいまい 相关服装版本），共 14 套。每套目录内含 `.moc3`（模型本体）、`.model3.json`（模型定义）、`.physics3.json`（物理运算）、`.2048/texture_00.png`（贴图）。 |
| `motion/15nene/` | 可复用的动作数据（`*.motion3.json`），共 317 个，按命名前缀分组：`face_*` 为表情，`w-*` 为头部/身体动作（如 `w-happy-*`、`w-normal-*`、`w-pure-*`、`w-adult-*`）。另含 `BuildMotionData.json`，记录该批动作/表情的清单。 |
| `live2d.min.js` | Live2D Cubism 2 运行时库，仅用于 Cubism 2 模型（`.model.json` / `.moc`）。 |
| `live2dcubismcore.min.js` | Live2D Cubism Core（Cubism 3/4）运行时库。**本目录的模型均为 Cubism 3 格式（`.moc3`），需使用该库**，`live2d.min.js` 不适用。 |

## 推荐示例模型

建议使用 `models/15nene/v2_15nene_unit/v2_15nene_unit.model3.json` 作为示例模型：

- 模型名前缀 `v2_15nene_unit`（`models/15nene/v2_15nene_unit/`）
- Cubism 3 模型（`.moc3`），贴图 `v2_15nene_unit.2048/texture_00.png`
- 在 `model3.json` 的 `FileReferences.Motions` 中声明的动作共 361 个
- ⚠️ 其中仅 70 个表情动作（`face_*`）能在 `motion/15nene/` 下找到同名文件；其余 291 个动作（`w-adult01-*`、`w-happy09-*` 等）在本目录中没有对应文件

> 注意：`model3.json` 中的动作路径写的是相对模型目录的 `motions/<动作名>.motion3.json`，而 `motion/15nene/` 下是平铺的 `<动作名>.motion3.json`。实际使用时需自行按动作名映射路径（或把 `motion/15nene/` 挂载/复制为模型目录下的 `motions/`）。
>
> 若希望模型声明与动作文件完全对得上，可改用 `models/15nene/15nene_unit/15nene_unit.model3.json`：它声明的 317 个动作与 `motion/15nene/` 下的 317 个 `motion3.json` **一一对应，无缺失**。

## 推荐基准动作（maimai 手元动画）

设计 maimai 手元动画时，建议以 wandahoi（わんだほーい）动作为基准：

- 实际文件：`motion/15nene/w-happy-wandahoi01.motion3.json`
- 该动作被 `models/15nene/15nene_unit/15nene_unit.model3.json` 引用，动作名为 `w-happy-wandahoi01`
- 时长 2.5s，60 FPS，`Loop: true`，含 56 条参数曲线（`ParamAngleX/Y/Z`、`ParamBodyAngleX/Y/Z`、`ParamPositionX/Y`、双臂/双手及腿部参数等），并在 0.2s 处带有 `eyeblink` 用户数据
- 另外 `v2_15nene_unit.model3.json` 中声明了同源动作 `w-special11-wandahoi`，但对应文件未随 `motion/15nene/` 提供；若以 `v2_15nene_unit` 为示例模型，请直接按上面的文件路径加载 `w-happy-wandahoi01`

## 其他说明

- 所有动作文件均为 Cubism 3 的 `motion3.json` 格式（`Version: 3`，`Meta.Fps` 多为 60），可由 `live2dcubismcore.min.js` 配套框架加载。
- 动作参数名与模型参数 ID 对应。同为 `15nene` 系列的不同服装模型参数集基本一致，动作通常可直接复用，但 `v2_` 版本与普通版本的可用动作集合并不相同（361 vs 317），实际使用前先校对目标模型缺失的参数以免动作丢帧或不生效。
