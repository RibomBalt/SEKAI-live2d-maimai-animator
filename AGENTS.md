本项目是“谱面驱动的 maimai AP 手元动作生成与预览工具链”：把 maidata 谱面（`maimai-assets/adx/*.zip`）转换为 Live2D 标准 `motion3.json`，并提供谱面预览器与叠加 Live2D 的手元视频。总体目标、产物清单、验收标准见 `GOAL.md`。

## 素材说明

- `public/`：Live2D 模型运行库、参考模型、参考 motion3.json。
  - 本目录模型均为 Cubism 3（`.moc3`），需用 `live2dcubismcore.min.js`，`live2d.min.js` 不适用。
  - 推荐基准模型 `models/15nene/15nene_unit/15nene_unit.model3.json`（其 317 个动作声明与 `motion/15nene/` 一一对应）；`v2_15nene_unit` 有 291 个动作缺失。
  - 基准动作 `motion/15nene/w-happy-wandahoi01.motion3.json`（2.5s、60 FPS，含 56 条参数曲线）。
  - `motion/15nene/` 为平铺目录，与 `model3.json` 中 `motions/<名>.motion3.json` 的相对路径不一致，加载时需按动作名映射。详见 `public/README.md`。
- `maimai-assets/`：maimai 素材。
  - `adx/`：谱面输入包（zip，内含 `maidata.txt`、`track.mp3`、`bg.png`），当前 3 首。
  - `videos/`：真人实拍手元视频的本地目录（仅保留 `.gitkeep`，视频不入库），素材来源见 `maimai-assets/README.md`；仅作节奏/风格参考，不用于提取手部坐标标签。
  - `assets/`：谱面预览 SVG 音符素材。
  - `simulator/`：Windows 参考模拟器目录（仅保留 `.gitkeep`，二进制不入库），来源见 `maimai-assets/README.md`；仅作行为参考，不假设可在 Linux 直接运行。

## 开发约定

- 主技术栈：Python（uv）负责谱面解析、动作生成与验收评测 CLI；Node（pnpm）负责浏览器端 Live2D/谱面预览渲染；ffmpeg 负责视频合成。若调整需同步更新本节。
- Python 代码按全局规范组织：顶层包 `live2d_maimai`（生成器/后端在 `live2d_maimai.backend`，渲染前端在 `live2d_maimai.frontend`），测试放 `tests/`，配置用 `config/config.yml`（Pydantic V2 校验），敏感配置用 `.env` + `.env.example`，格式化用 ruff，`pyproject.toml` 需含 `[build-system]` 与 `[tool.setuptools.packages.find]`（当前为空壳，首次搭建 Python 包时补齐）。
- 依赖：Python 用 `uv add`，Node 用 `pnpm add`；需补充环境或手动安装的工具（如 playwright/puppeteer、pytorch 系列）先告知用户。预装环境：agent-browser、ffmpeg、nodejs/pnpm、python/uv。
- 临时文件放 `tmp/`；生成产物放 `artifacts/`（`.gitignore` 忽略其下 evidence、motion3、chart、videos、media、tmp 等派生物，已入库的小体积 `RESULTS*.md`/`SLIDES*.csv` 除外），交付前确认产物与可复现命令。
- `README.md` 引用的图片、JSON 等静态素材复制到 `docs/evidence/` 下，并在 `README.md` 中使用 `docs/` 路径引用；`artifacts/` 下原始生成物会被忽略，不直接作为文档引用。视频文件不入库，如需引用按 `README.md` 结尾“视频引用说明”处理（压缩后放 `docs/`、使用视频网站外链或移除引用）。
- `maimai-assets/simulator/` 与 `maimai-assets/videos/` 的素材文件不入库（目录以 `.gitkeep` 保留，本地文件由 `.gitignore` 忽略）；不再使用 Git LFS，来源引用见 `maimai-assets/README.md`。
- 用户只提供总体需求与实现方向参考，实现路径、技术选型、实现细节可自主决定，不必过问用户。
- 对小而明确的任务可派发低级模型以降低 token 预算；派发子代理前须先读技能 `subagent-routing`，并核对当前可用模型名后再指定。

## 硬性约束

- **判定优先**：手部判定点的位置与判定时刻不得被自然化、表情或身体动作改变；额外动作只能叠加在不影响判定点的参数上。
- 覆盖全部音符类型，包括 slide 多段轨迹与 `slide_time`、each/break/ex 修饰、touch/touch-hold、同时押；具体要求见 `GOAL.md` 验收标准。
- 交付前必须实际渲染验证（浏览器 WebGL 加载模型并播放 motion，或等价运行时），不能仅检查 JSON 合法性；需按 `GOAL.md` 给出误差统计与抽样证据。
- 不得修改 `public/`、`maimai-assets/` 下原始素材；解压、抽帧等中间产物写入 `tmp/` 或 `artifacts/`。
- 手部参数可达性不确定时，先做最小可复现 spike 验证基准模型能否覆盖谱面坐标范围，再确定方案。
