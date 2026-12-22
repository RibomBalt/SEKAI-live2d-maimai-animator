# maimai-assets

`live2d-maimai` 项目的素材与测试数据目录。

## 目录说明

- `adx/`：几首 maimai 歌曲的压缩包，每个包内含 `maidata.txt`（标准谱面）、`track.mp3`（音源）、`bg.png`（曲绘）。
- `videos/`：参考手元视频（摄像机实拍）的本地目录；视频文件不入库，仅保留 `.gitkeep`，来源见下方“来源引用”。
- `simulator/`：参考模拟器 MajdataView 的本地目录；二进制文件不入库，仅保留 `.gitkeep`，来源见下方“来源引用”。
- `assets/`：谱面预览用的 SVG 音符素材（100×100 viewBox，透明背景）。

## 音符素材

命名规则：`<类型>-<修饰>.svg`。

- 基础：`tap`、`hold`、`slide-head`（星星头）、`slide`（滑条轨迹）、`touch`、`touch-hold`
- 同时押（黄色）：`tap-each`、`hold-each`、`slide-head-each`、`slide-each`、`touch-each`、`touch-hold-each`
- Break（橙红）：`tap-break`、`hold-break`、`slide-head-break`、`slide-break`
- EX（金色光环）：`tap-ex`、`hold-ex`、`slide-head-ex`、`tap-break-ex`、`hold-break-ex`、`slide-head-break-ex`

## 来源引用

### 参考视频（Bilibili）

| `adx/` | 曲名 | 来源 |
| --- | --- | --- |
| `[DX] 7 Wonders.zip` | 7 Wonders | [Bilibili BV18yP2zCERk](https://www.bilibili.com/video/BV18yP2zCERk)（【non（のん）】 7 Wonders MASTER 最速理論値ALLPERFECT+（101.0000%）【maimai手元動画】） |
| `[DX] 系ぎて.zip` | 系ぎて | [Bilibili BV1Lp4219752](https://www.bilibili.com/video/BV1Lp4219752)（▶よしき◀ 【maimai】系ぎて Re:MASTER 初理论值ALLPERFECT!!!!!!!） |
| `[ST] ウミユリ海底譚.zip` | ウミユリ海底譚 | [Bilibili BV1Co4y117qz](https://www.bilibili.com/video/BV1Co4y117qz)（【maimai】海百合海底谭 紫谱 Lv.13 理论值AP手元 (ウミユリ海底譚 MASTER ALL PERFECT+)） |

### 参考模拟器

- 项目：[LingFeng-bbben/MajdataView](https://github.com/LingFeng-bbben/MajdataView)
- 版本：`v4.3.1`（[Majdata-3b329da-5aad37e.7z](https://github.com/LingFeng-bbben/MajdataView/releases/download/v4.3.1/Majdata-3b329da-5aad37e.7z)）
