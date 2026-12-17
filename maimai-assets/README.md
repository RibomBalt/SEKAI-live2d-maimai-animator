# maimai-assets

`live2d-maimai` 项目的素材与测试数据目录。

## 目录说明

- `adx/`：几首 maimai 歌曲的压缩包，每个包内含 `maidata.txt`（标准谱面）、`track.mp3`（音源）、`bg.png`（曲绘）。
- `videos/`：与 `adx/` 中歌曲对应的参考手元视频（摄像机实拍）。
- `assets/`：谱面预览用的 SVG 音符素材（100×100 viewBox，透明背景）。

## 音符素材

命名规则：`<类型>-<修饰>.svg`。

- 基础：`tap`、`hold`、`slide-head`（星星头）、`slide`（滑条轨迹）、`touch`、`touch-hold`
- 同时押（黄色）：`tap-each`、`hold-each`、`slide-head-each`、`slide-each`、`touch-each`、`touch-hold-each`
- Break（橙红）：`tap-break`、`hold-break`、`slide-head-break`、`slide-break`
- EX（金色光环）：`tap-ex`、`hold-ex`、`slide-head-ex`、`tap-break-ex`、`hold-break-ex`、`slide-head-break-ex`

## 歌曲对应关系

| `adx/` | 曲名 | `videos/` |
| --- | --- | --- |
| `[DX] 7 Wonders.zip` | 7 Wonders | `1-【non（のん）】 7 Wonders MASTER 最速理論値ALLPERFECT+（101.0000%）【maimai手元動画】-1080P 高清-AVC.mp4` |
| `[DX] 系ぎて.zip` | 系ぎて | `1-▶よしき◀ 【maimai】系ぎて ReMASTER 初理论值ALLPERFECT!!!!!!!-720P 准高清-AVC.mp4` |
| `[ST] ウミユリ海底譚.zip` | ウミユリ海底譚 | `1-【maimai】海百合海底谭 紫谱 Lv.13 理论值AP手元 (ウミユリ海底譚 MASTER ALL PERFECT+)-1080P 60帧-AVC.mp4` |
