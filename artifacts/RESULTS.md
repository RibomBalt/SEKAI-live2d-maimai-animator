# 手元验收记录 · v2_15nene_unit

切换模型　[15nene_unit](RESULTS-15nene_unit.md)

Chrome 运行 Cubism Core 并用 WebGL 2 回放。13 / 13 份动作通过默认检查。计入帧间扫键、掌面覆盖、内外键纵连、WiFi 双手展开、错位、留尾和交汇处换手后，**8,623 / 8,623 个接触命中**。全部直接测量，最大位置误差 **13.499 px**。最大时间偏差 **16.567 ms**，其中 28 个接触超过 8 ms 的目标。

- **内外键纵连**　同号内屏 A 区和外键均可计分。若固定要求外键中心，21 次内屏击打超出 24 px。
- **快速交互**　共识别 363 个快速往返三连击，其中 363 个使用左右手交替。长交互中的三连击允许重叠。
- **星星错位**　55 条轨迹推迟起划，保留完整路径和终点时刻。若按原谱滑轨时钟逐时检查，100 条轨迹超出 24 px。起划延迟单列，未并入击打时间误差。
- **帧间扫键**　仅看 60 FPS 视频帧会漏采 19 个接触。单独按两处掌心、24 px 容差和单帧最多移动一个相邻键弦长估算，至少 14 个接触无法在固定帧上同时满足条件。若要求远离触摸组的实体按键也都在固定帧上命中，漏采下限为 18 个。

以上是本工具的判定结果。目标轨迹与时间窗取自谱面，实际手序和误差从磁盘动作回放测得。街机未参与计分。详见[方法与复现命令](../README.md)。

## 命中与覆盖

瞬时击打允许偏差 ±1 帧。保持按 240 Hz 检查，滑轨按 480 Hz 检查，另含每个折点及首尾。保持和每段滑轨固定用手，分掌交汇处可换手，长星休息段保留原断点。WiFi 两边各计一条，中线误差仅作诊断。位置按采样点统计，时间按接触统计。

| 动作 | 接触 | 命中率 | 位置 P95 / 最大 (px) | 最大时间偏差 (ms) | 超过 8 ms | 固定帧漏采 | 报告 | 截图 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| [7-wonders-d2-v2](7-wonders-d2-v2.motion3.json) | 262 | 100.00% | 0.042 / 0.062 | 7.900 | 0 | 0 | [通过](evidence/7-wonders-d2-v2/report.json) | [叠加](evidence/7-wonders-d2-v2/slide.jpg) · [谱面](evidence/7-wonders-d2-v2/chart.jpg) |
| [7-wonders-d3-v2](7-wonders-d3-v2.motion3.json) | 356 | 100.00% | 0.043 / 0.062 | 0.000 | 0 | 0 | [通过](evidence/7-wonders-d3-v2/report.json) | [叠加](evidence/7-wonders-d3-v2/slide.jpg) · [谱面](evidence/7-wonders-d3-v2/chart.jpg) |
| [7-wonders-d4-v2](7-wonders-d4-v2.motion3.json) | 704 | 100.00% | 0.047 / 8.021 | 7.900 | 0 | 0 | [通过](evidence/7-wonders-d4-v2/report.json) | [叠加](evidence/7-wonders-d4-v2/wifi.jpg) · [谱面](evidence/7-wonders-d4-v2/chart.jpg) |
| [7-wonders-d5-v2](7-wonders-d5-v2.motion3.json) | 1,286 | 100.00% | 0.045 / 9.365 | 16.567 | 6 | 3 | [通过](evidence/7-wonders-d5-v2/report.json) | [叠加](evidence/7-wonders-d5-v2/wifi.jpg) · [谱面](evidence/7-wonders-d5-v2/chart.jpg) |
| [tsunagite-d2-v2](tsunagite-d2-v2.motion3.json) | 344 | 100.00% | 0.035 / 0.058 | 0.000 | 0 | 0 | [通过](evidence/tsunagite-d2-v2/report.json) | [叠加](evidence/tsunagite-d2-v2/slide.jpg) · [谱面](evidence/tsunagite-d2-v2/chart.jpg) |
| [tsunagite-d3-v2](tsunagite-d3-v2.motion3.json) | 539 | 100.00% | 0.049 / 0.061 | 0.000 | 0 | 0 | [通过](evidence/tsunagite-d3-v2/report.json) | [叠加](evidence/tsunagite-d3-v2/slide.jpg) · [谱面](evidence/tsunagite-d3-v2/chart.jpg) |
| [tsunagite-d4-v2](tsunagite-d4-v2.motion3.json) | 747 | 100.00% | 0.045 / 13.038 | 16.567 | 3 | 2 | [通过](evidence/tsunagite-d4-v2/report.json) | [叠加](evidence/tsunagite-d4-v2/wifi.jpg) · [谱面](evidence/tsunagite-d4-v2/chart.jpg) |
| [tsunagite-d5-v2](tsunagite-d5-v2.motion3.json) | 1,201 | 100.00% | 0.041 / 7.071 | 16.567 | 8 | 4 | [通过](evidence/tsunagite-d5-v2/report.json) | [叠加](evidence/tsunagite-d5-v2/wifi.jpg) · [谱面](evidence/tsunagite-d5-v2/chart.jpg) |
| [tsunagite-d6-v2](tsunagite-d6-v2.motion3.json) | 1,402 | 100.00% | 0.043 / 13.499 | 16.567 | 11 | 10 | [通过](evidence/tsunagite-d6-v2/report.json) | [叠加](evidence/tsunagite-d6-v2/wifi.jpg) · [谱面](evidence/tsunagite-d6-v2/chart.jpg) |
| [umiyuri-d2-v2](umiyuri-d2-v2.motion3.json) | 180 | 100.00% | 0.041 / 0.059 | 0.000 | 0 | 0 | [通过](evidence/umiyuri-d2-v2/report.json) | [叠加](evidence/umiyuri-d2-v2/slide.jpg) · [谱面](evidence/umiyuri-d2-v2/chart.jpg) |
| [umiyuri-d3-v2](umiyuri-d3-v2.motion3.json) | 380 | 100.00% | 0.045 / 0.062 | 0.000 | 0 | 0 | [通过](evidence/umiyuri-d3-v2/report.json) | [叠加](evidence/umiyuri-d3-v2/slide.jpg) · [谱面](evidence/umiyuri-d3-v2/chart.jpg) |
| [umiyuri-d4-v2](umiyuri-d4-v2.motion3.json) | 463 | 100.00% | 0.051 / 0.062 | 0.000 | 0 | 0 | [通过](evidence/umiyuri-d4-v2/report.json) | [叠加](evidence/umiyuri-d4-v2/slide.jpg) · [谱面](evidence/umiyuri-d4-v2/chart.jpg) |
| [umiyuri-d5-v2](umiyuri-d5-v2.motion3.json) | 759 | 100.00% | 0.044 / 0.064 | 0.000 | 0 | 0 | [通过](evidence/umiyuri-d5-v2/report.json) | [叠加](evidence/umiyuri-d5-v2/slide.jpg) · [谱面](evidence/umiyuri-d5-v2/chart.jpg) |

## 各类音符的实测误差

| 判定类型 | 接触数 | 漏判 | 位置最大 (px) | 时间最大 (ms) | 超过 8 ms | 固定帧漏采 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tap | 6,658 | 0 | 0.058 | 16.567 | 1 | 0 |
| Hold | 505 | 0 | 0.069 | 0.000 | 0 | 0 |
| 星头 | 496 | 0 | 0.053 | 0.000 | 0 | 0 |
| 滑轨 | 501 | 0 | 13.499 | 0.000 | 0 | 0 |
| WiFi 两侧 | 20 | 0 | 0.056 | 0.000 | 0 | 0 |
| Touch | 426 | 0 | 12.578 | 16.567 | 26 | 19 |
| Touch Hold | 17 | 0 | 13.000 | 14.286 | 1 | 0 |

超过 8 ms 的 28 个接触都来自同时要求三个或更多点的 12 组扫键。每组的用手、谱面时刻、命中时刻和固定帧误差见对应报告的 `outside_target`。

## 掌面覆盖与离屏动作

每只手在音频时间轴上单独记录离屏、触屏与敲击。用回放识别的触点反查手的状态，再检查休息手势的抬手深度、手型混合和恢复。星头和滑轨可由不同的手完成。

普通点按与保持按掌心计。宽 TOUCH 和分掌滑轨按每只手单独测量。在 1080p 画面取不透明度至少 50% 的手套像素，计算包住这些像素的凸包。同一只手的指缝计入掌面，内部记 0 px，外部量到边界。两手同时触屏时按原始像素检查重叠。另用掌心复测规划轨迹。

- 掌心控制偏差最大为 0.069 px。共检查 61 个宽 Touch 感应点，其中 61 个距指定掌心超过 24 px。
- 分掌滑轨共检查 8,609 个时刻，其中 0 个时刻两掌纹理重叠。此项限于分掌轨迹的实际划动区间。
- 14 条长轨分为前划和补尾，双手空闲时插入 6 次整理手套或擦汗动作。40 条已启动轨道被其他触屏动作提前划去一段。越界或整条提前清除的记录有 0 条。

| 动作 | 掌心控制最大偏差 (px) | 宽 Touch 数 | 分掌轨迹 | 留尾轨迹 | 提前消轨 | 双手状态 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 7-wonders-d2-v2 | 0.062 | 0 | 0 | 0 | 0 | [通过](evidence/7-wonders-d2-v2/report.json) |
| 7-wonders-d3-v2 | 0.062 | 0 | 0 | 0 | 0 | [通过](evidence/7-wonders-d3-v2/report.json) |
| 7-wonders-d4-v2 | 0.065 | 4 | 6 | 2 | 0 | [通过](evidence/7-wonders-d4-v2/report.json) |
| 7-wonders-d5-v2 | 0.066 | 39 | 4 | 2 | 2 | [通过](evidence/7-wonders-d5-v2/report.json) |
| tsunagite-d2-v2 | 0.058 | 2 | 0 | 0 | 0 | [通过](evidence/tsunagite-d2-v2/report.json) |
| tsunagite-d3-v2 | 0.061 | 0 | 0 | 0 | 0 | [通过](evidence/tsunagite-d3-v2/report.json) |
| tsunagite-d4-v2 | 0.069 | 4 | 20 | 3 | 2 | [通过](evidence/tsunagite-d4-v2/report.json) |
| tsunagite-d5-v2 | 0.058 | 0 | 6 | 3 | 18 | [通过](evidence/tsunagite-d5-v2/report.json) |
| tsunagite-d6-v2 | 0.069 | 12 | 8 | 4 | 18 | [通过](evidence/tsunagite-d6-v2/report.json) |
| umiyuri-d2-v2 | 0.059 | 0 | 0 | 0 | 0 | [通过](evidence/umiyuri-d2-v2/report.json) |
| umiyuri-d3-v2 | 0.062 | 0 | 0 | 0 | 0 | [通过](evidence/umiyuri-d3-v2/report.json) |
| umiyuri-d4-v2 | 0.062 | 0 | 0 | 0 | 0 | [通过](evidence/umiyuri-d4-v2/report.json) |
| umiyuri-d5-v2 | 0.064 | 0 | 0 | 0 | 0 | [通过](evidence/umiyuri-d5-v2/report.json) |

### 7-wonders-d5-v2 的长星

[前划结束](http://127.0.0.1:4173/?song=7-wonders-d5-v2&inspect=tail&t=79.60078655503465)在 79.601 秒，补尾从 83.639 秒开始。两次划动间隔 4.04 秒，断点相隔 0.000 px。[整理手套与补尾](evidence/7-wonders-d5-v2/tail.jpg) · [逐段实测](evidence/7-wonders-d5-v2/handplay.json)

[双 V 换手与 Touch 分工](evidence/7-wonders-d5-v2/roles.jpg)　对离屏换位和接轨另取 172 个样本，掌面重叠 0 次。

- 86.25 秒双 V 的 21 个触屏画面中，掌心横坐标反序 5 帧。随后 L 接 Touch，星星起划附近单帧最大位移 62.22 px。

- 91.25 秒双 V 的 21 个触屏画面中，掌心横坐标反序 5 帧。随后 R 接 Touch，星星起划附近单帧最大位移 62.22 px。

[宽 Touch](evidence/7-wonders-d5-v2/wide-touch.jpg) · [双扫与腰部动作](evidence/7-wonders-d5-v2/wheel.jpg) · [机台投影记录](evidence/7-wonders-d5-v2/wonders.json)

[短投影下的袖子对照](evidence/7-wonders-d5-v2/sleeves.jpg)

### tsunagite-d6-v2 的长星

[前划结束](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=tail&t=115.54787907845439)在 115.548 秒，补尾从 119.387 秒开始。两次划动间隔 3.84 秒，断点相隔 0.000 px。[擦汗与补尾](evidence/tsunagite-d6-v2/tail.jpg) · [逐段实测](evidence/tsunagite-d6-v2/handplay.json)

## 内外键纵连

7 组共 41 击，按原谱时刻交替击打同号内屏 A 区和外键。若仅接受原外键中心 24 px 内的落点，21 击会超界。中间各拍同时检查上一只手相对前一击的平面位移和离开屏幕的深度，首尾不计回弹。R、L 分别指角色右手和左手。点击起点可在本地预览逐击查看。

| 动作 | 起点 → 终点 (s) | 手序 | 落点 | 最大误差 (px) | 最近显示帧最大误差 (px) | 最小回弹 平面 / 深度 (px) | 最小掌距 (px) | 60 FPS 可辨 |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| tsunagite-d6-v2 | [36.2645](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=jack&t=36.26446509075488&rate=0.25) → 36.4334 | `RLRL` | 8 / A8 | 0.02 | 9.69 | 67.4 / 54.0 | 85.4 | 是 |
| tsunagite-d6-v2 | [37.2780](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=jack&t=37.27797860426844&rate=0.25) → 37.4469 | `LRLR` | 1 / A1 | 0.02 | 7.27 | 67.4 / 54.0 | 87.5 | 是 |
| tsunagite-d6-v2 | [38.9672](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=jack&t=38.967167793457676&rate=0.25) → 39.1361 | `LRLR` | 1 / A1 | 0.02 | 13.06 | 67.4 / 54.0 | 87.5 | 是 |
| tsunagite-d6-v2 | [39.9807](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=jack&t=39.980681306971235&rate=0.25) → 40.1496 | `RLRL` | 8 / A8 | 0.02 | 8.22 | 67.4 / 54.0 | 87.5 | 是 |
| tsunagite-d6-v2 | [112.2715](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=jack&t=112.27145033995019&rate=0.25) → 112.5248 | `LRLR` | 3 / A3 | 0.04 | 9.59 | 66.6 / 54.0 | 115.2 | 是 |
| tsunagite-d6-v2 | [124.0958](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=jack&t=124.09577466427446&rate=0.25) → 124.7715 | `RLRLRLRLRLRLRLRLR` | A1 / 1 | 0.02 | 10.50 | 67.4 / 54.0 | 87.5 | 是 |
| tsunagite-d6-v2 | [149.4336](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=jack&t=149.4336125021121&rate=0.25) → 149.6870 | `RLRL` | 8 / A8 | 0.02 | 6.30 | 67.4 / 54.0 | 87.5 | 是 |

在 tsunagite-d6-v2 第 7446–7486 帧（从 0 开始），17 击各自落在不同的最近显示帧。最大掌心误差 10.50 px。中间每拍，另一手相对上一次击打画面至少移开 61.5 px，离面至少 49.3 px。

## 触摸接滑轨

按同一组触摸与滑轨的起止时刻汇总。谱面时长从星星启动算起，实际时长从手起划算起，保留谱面终点。速度倍数按同一路程的平均速度计算。峰值取起止前后各延伸 50 ms 的 60 FPS 画面，追踪起划手，计算每帧移动距离和相邻两帧移动距离之差的绝对值。加速度取二维位置的二阶差分长度。

| 动作 | 星星启动 (s) | 轨迹 | 谱面时长 (ms) | 最短实划 (ms) | 最高倍速 | 掌心位移 / 变化 (px) | 掌心 / 肘部加速度 (px/帧²) |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 7-wonders-d5-v2 | [58.7500](http://127.0.0.1:4173/?song=7-wonders-d5-v2&inspect=feed&t=58.75000000000027&rate=0.25) | `1-4[8:1]` / `5-8[8:1]` | 178.57 | 138.57 | 1.29× | 171.1 / 151.3 | 151.7 / 57.8 |
| 7-wonders-d5-v2 | [88.9286](http://127.0.0.1:4173/?song=7-wonders-d5-v2&inspect=feed&t=88.92857142857062&rate=0.25) | `6<3[4:1]` | 357.14 | 357.14 | 1.00× | 62.2 / 44.4 | 44.6 / 17.5 |
| 7-wonders-d5-v2 | [93.9286](http://127.0.0.1:4173/?song=7-wonders-d5-v2&inspect=feed&t=93.92857142857045&rate=0.25) | `3>6[4:1]` | 357.14 | 357.14 | 1.00× | 62.2 / 44.4 | 44.6 / 17.6 |
| tsunagite-d4-v2 | [49.7715](http://127.0.0.1:4173/?song=tsunagite-d4-v2&inspect=feed&t=49.77145033994888&rate=0.25) | `4>5[2:1]` | 1351.35 | 1351.35 | 1.00× | 23.1 / 13.1 | 13.1 / 9.3 |
| tsunagite-d4-v2 | [136.5958](http://127.0.0.1:4173/?song=tsunagite-d4-v2&inspect=feed&t=136.59577466427223&rate=0.25) | `5b<8[8:1]` | 168.92 | 129.94 | 1.30× | 135.7 / 81.8 | 95.7 / 64.0 |
| tsunagite-d4-v2 | [137.2715](http://127.0.0.1:4173/?song=tsunagite-d4-v2&inspect=feed&t=137.2714503399479&rate=0.25) | `1b>4[8:1]` | 168.92 | 129.94 | 1.30× | 128.7 / 67.4 | 89.5 / 58.1 |
| tsunagite-d4-v2 | [137.9471](http://127.0.0.1:4173/?song=tsunagite-d4-v2&inspect=feed&t=137.94712601562358&rate=0.25) | `5b<8[8:1]b` | 168.92 | 129.94 | 1.30× | 106.4 / 58.5 | 58.9 / 36.3 |
| tsunagite-d4-v2 | [138.6228](http://127.0.0.1:4173/?song=tsunagite-d4-v2&inspect=feed&t=138.62280169129926&rate=0.25) | `1b>4[8:1]b` | 168.92 | 168.92 | 1.00× | 78.9 / 49.9 | 49.9 / 33.3 |
| tsunagite-d4-v2 | [139.2985](http://127.0.0.1:4173/?song=tsunagite-d4-v2&inspect=feed&t=139.29847736697494&rate=0.25) | `3bv1[8:1]` | 168.92 | 128.92 | 1.31× | 117.8 / 75.6 | 101.9 / 40.0 |
| tsunagite-d4-v2 | [139.9742](http://127.0.0.1:4173/?song=tsunagite-d4-v2&inspect=feed&t=139.9741530426506&rate=0.25) | `7bv5[8:1]` | 168.92 | 168.92 | 1.00× | 67.1 / 37.0 | 49.0 / 19.0 |
| tsunagite-d5-v2 | [49.7715](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=feed&t=49.77145033994884&rate=0.25) | `4>5[2:1]` / `5<4[2:1]` | 1351.35 | 1334.00 | 1.01× | 87.6 / 60.4 | 61.1 / 42.9 |
| tsunagite-d5-v2 | [120.7174](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=feed&t=120.71739628589579&rate=0.25) | `1>4[8:1]` / `8<5[8:1]` | 168.92 | 148.16 | 1.14× | 90.1 / 60.0 | 63.5 / 56.4 |
| tsunagite-d5-v2 | [121.3931](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=feed&t=121.39307196157147&rate=0.25) | `7<4[8:1]` / `8>3[8:1]` | 168.92 | 156.42 | 1.08× | 108.3 / 84.0 | 89.7 / 62.0 |
| tsunagite-d5-v2 | [122.0687](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=feed&t=122.06874763724714&rate=0.25) | `1<6[8:1]` / `2>5[8:1]` | 168.92 | 149.51 | 1.13× | 89.5 / 59.9 | 63.7 / 41.5 |
| tsunagite-d5-v2 | [122.7444](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=feed&t=122.74442331292282&rate=0.25) | `7<4[8:1]` / `8>3[8:1]` | 168.92 | 156.42 | 1.08× | 92.2 / 68.8 | 73.2 / 50.0 |
| tsunagite-d5-v2 | [123.4201](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=feed&t=123.4200989885985&rate=0.25) | `1>4[8:1]` / `8<5[8:1]` | 168.92 | 150.86 | 1.12× | 89.0 / 59.8 | 64.0 / 53.0 |
| tsunagite-d5-v2 | [147.0687](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=feed&t=147.0687476372474&rate=0.25) | `4>6[2:3]` | 2027.03 | 2027.03 | 1.00× | 25.3 / 12.9 | 13.6 / 9.3 |
| tsunagite-d6-v2 | [49.7715](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=49.771450339949105&rate=0.25) | `4>5[2:1]` / `5<4[2:1]` | 1351.35 | 1334.00 | 1.01× | 87.6 / 60.4 | 61.1 / 43.0 |
| tsunagite-d6-v2 | [104.1633](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=104.1633422318421&rate=0.25) | `1b-4[8:1]` | 168.92 | 168.92 | 1.00× | 62.0 / 47.9 | 52.0 / 44.9 |
| tsunagite-d6-v2 | [104.6701](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=104.67009898859885&rate=0.25) | `7b-2[8:1]` | 168.92 | 168.92 | 1.00× | 62.0 / 43.4 | 47.3 / 40.6 |
| tsunagite-d6-v2 | [105.1769](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=105.17685574535561&rate=0.25) | `4b-1[8:1]` | 168.92 | 168.92 | 1.00× | 62.0 / 37.9 | 37.9 / 21.2 |
| tsunagite-d6-v2 | [105.6836](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=105.68361250211237&rate=0.25) | `6b-4-7-3[8:3]` | 506.76 | 506.76 | 1.00× | 58.9 / 50.1 | 99.9 / 73.5 |
| tsunagite-d6-v2 | [106.8660](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=106.8660449345448&rate=0.25) | `1b-6[8:1]` | 168.92 | 168.92 | 1.00× | 62.0 / 47.7 | 50.5 / 34.7 |
| tsunagite-d6-v2 | [107.3728](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=107.37280169130156&rate=0.25) | `4b-1[8:1]` | 168.92 | 168.92 | 1.00× | 62.0 / 33.1 | 33.1 / 23.2 |
| tsunagite-d6-v2 | [107.8796](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=107.87955844805832&rate=0.25) | `6b-1[8:1]` | 168.92 | 168.92 | 1.00× | 62.0 / 38.7 | 42.3 / 35.2 |
| tsunagite-d6-v2 | [120.7174](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=120.71739628589607&rate=0.25) | `1>4[16:1]` / `8<5[16:1]` | 84.46 | 65.70 | 1.29× | 205.2 / 103.8 | 136.2 / 117.7 |
| tsunagite-d6-v2 | [121.3931](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=121.39307196157175&rate=0.25) | `7<4[16:1]` / `8>3[16:1]` | 84.46 | 71.96 | 1.17× | 187.8 / 98.8 | 142.1 / 143.4 |
| tsunagite-d6-v2 | [122.0687](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=122.06874763724743&rate=0.25) | `1<6[16:1]` / `2>5[16:1]` | 84.46 | 67.05 | 1.26× | 201.2 / 93.3 | 132.4 / 99.1 |
| tsunagite-d6-v2 | [122.7444](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=122.7444233129231&rate=0.25) | `1>4[16:1]` / `8<5[16:1]` | 84.46 | 71.96 | 1.17× | 187.8 / 105.9 | 145.2 / 92.2 |
| tsunagite-d6-v2 | [123.4201](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=123.42009898859878&rate=0.25) | `4>1[16:1]` / `5<8[16:1]` | 84.46 | 68.40 | 1.23× | 197.3 / 85.4 | 129.0 / 99.7 |

- [tsunagite-d4-v2 · 3.9444 s](http://127.0.0.1:4173/?song=tsunagite-d4-v2&inspect=feed&t=3.9444410138563257&rate=0.25)　镜像双弧同时经过一个公共折点，双手在此交换后半段。起划 3.4022 s，收尾 10.3924 s。
- [tsunagite-d5-v2 · 50.4589 s](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=feed&t=50.45893983460493&rate=0.25)　镜像双弧同时经过一个公共折点，双手在此交换后半段。起划 49.7888 s，收尾 51.1228 s。
- [tsunagite-d6-v2 · 50.4589 s](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=feed&t=50.45893983460519&rate=0.25)　镜像双弧同时经过一个公共折点，双手在此交换后半段。起划 49.7888 s，收尾 51.1228 s。

## 4、5 键的肩肘姿势

统计实测落掌、长按起点和滑轨终点。大臂相对竖直向下的绝对偏角和肘至腕投影长度均取中位数。同侧为角色左手打 4、右手打 5，跨身击打单列。点击动作名从第一次低键开始逐拍查看。每个接触的时间、键号、手别和测量值见逐谱报告的 `low_reaches`。

| 动作 | 同侧 4 键 次数 / 角度 / 小臂 | 同侧 5 键 次数 / 角度 / 小臂 | 跨身 次数 / 角度 / 小臂 |
| --- | ---: | ---: | ---: |
| [7-wonders-d2-v2](http://127.0.0.1:4173/?song=7-wonders-d2-v2&inspect=low&t=18.928571428571434&wrists=1&rate=0.25) | 11 / 10.8° / 103.1 px | 13 / 11.0° / 108.2 px | 33 / 10.1° / 232.4 px |
| [7-wonders-d3-v2](http://127.0.0.1:4173/?song=7-wonders-d3-v2&inspect=low&t=8.928571428571429&wrists=1&rate=0.25) | 11 / 11.2° / 94.4 px | 10 / 11.0° / 87.1 px | 60 / 9.9° / 224.5 px |
| [7-wonders-d4-v2](http://127.0.0.1:4173/?song=7-wonders-d4-v2&inspect=low&t=7.142857142857143&wrists=1&rate=0.25) | 39 / 12.5° / 78.4 px | 36 / 12.0° / 77.0 px | 92 / 9.3° / 227.0 px |
| [7-wonders-d5-v2](http://127.0.0.1:4173/?song=7-wonders-d5-v2&inspect=low&t=3.7053571428571432&wrists=1&rate=0.25) | 94 / 12.2° / 80.9 px | 104 / 12.7° / 80.5 px | 141 / 7.8° / 230.5 px |
| [tsunagite-d2-v2](http://127.0.0.1:4173/?song=tsunagite-d2-v2&inspect=low&t=18.02122184751155&wrists=1&rate=0.25) | 32 / 10.9° / 102.8 px | 23 / 11.0° / 99.6 px | 20 / 10.3° / 231.3 px |
| [tsunagite-d3-v2](http://127.0.0.1:4173/?song=tsunagite-d3-v2&inspect=low&t=2.7027027027027026&wrists=1&rate=0.25) | 29 / 10.9° / 107.1 px | 30 / 11.3° / 105.6 px | 53 / 9.8° / 223.9 px |
| [tsunagite-d4-v2](http://127.0.0.1:4173/?song=tsunagite-d4-v2&inspect=low&t=2.7027027027027026&wrists=1&rate=0.25) | 76 / 11.9° / 97.3 px | 76 / 12.1° / 82.4 px | 56 / 8.7° / 241.8 px |
| [tsunagite-d5-v2](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=low&t=2.7238175675675675&wrists=1&rate=0.25) | 97 / 11.7° / 75.0 px | 103 / 12.2° / 76.6 px | 95 / 7.5° / 227.5 px |
| [tsunagite-d6-v2](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=low&t=9.630950747702016&wrists=1&rate=0.25) | 142 / 13.1° / 72.6 px | 135 / 12.8° / 74.2 px | 126 / 6.5° / 236.6 px |
| [umiyuri-d2-v2](http://127.0.0.1:4173/?song=umiyuri-d2-v2&inspect=low&t=14.0&wrists=1&rate=0.25) | 18 / 10.7° / 103.2 px | 21 / 10.7° / 103.6 px | 12 / 10.5° / 229.4 px |
| [umiyuri-d3-v2](http://127.0.0.1:4173/?song=umiyuri-d3-v2&inspect=low&t=4.0&wrists=1&rate=0.25) | 40 / 11.0° / 93.7 px | 36 / 11.0° / 92.5 px | 38 / 10.0° / 231.1 px |
| [umiyuri-d4-v2](http://127.0.0.1:4173/?song=umiyuri-d4-v2&inspect=low&t=3.0&wrists=1&rate=0.25) | 50 / 11.7° / 82.7 px | 50 / 11.7° / 87.0 px | 35 / 10.1° / 231.4 px |
| [umiyuri-d5-v2](http://127.0.0.1:4173/?song=umiyuri-d5-v2&inspect=low&t=2.0&wrists=1&rate=0.25) | 81 / 11.8° / 90.5 px | 82 / 11.9° / 85.3 px | 76 / 8.5° / 247.2 px |

- 同侧 4 键共 720 次，大臂偏角中位数 11.7°，P95 为 16.3°，最大 26.7°。
- 同侧 5 键共 719 次，大臂偏角中位数 11.8°，P95 为 16.6°，最大 29.3°。
- 跨身 4、5 键共 837 次，大臂偏角中位数 8.7°，P95 为 12.2°，最大 32.8°。

## 手序与手腕

腕角取肘至腕和腕至掌心两条向量的夹角。帧差取相邻展示帧的有符号角度变化绝对值。快速移动指该手单帧位移超过 40 px。掌向转动是手掌在画面中的绝对转角。单位均为度。

| 动作 | 交替 / 三连击 | 错位轨迹 | 错位尾点最大误差 (px) | 腕角 P95 / 最大 | 快移腕角帧差 P95 | 最大腕角帧差 | 最大掌向转动 / 帧 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 7-wonders-d2-v2 | 0 / 0 | 0 | — | 5.76 / 6.85 | 0.054 | 0.460 | 8.14 |
| 7-wonders-d3-v2 | 0 / 0 | 0 | — | 5.68 / 6.80 | 0.302 | 0.460 | 8.19 |
| 7-wonders-d4-v2 | 82 / 82 | 0 | — | 5.97 / 6.85 | 0.460 | 0.460 | 16.48 |
| 7-wonders-d5-v2 | 115 / 115 | 9 | 0.038 | 6.04 / 6.85 | 0.460 | 0.460 | 16.62 |
| tsunagite-d2-v2 | 0 / 0 | 0 | — | 5.86 / 6.85 | 0.460 | 0.460 | 8.08 |
| tsunagite-d3-v2 | 0 / 0 | 0 | — | 5.77 / 6.85 | 0.460 | 0.460 | 8.23 |
| tsunagite-d4-v2 | 27 / 27 | 5 | 0.032 | 5.96 / 6.85 | 0.460 | 0.460 | 17.23 |
| tsunagite-d5-v2 | 63 / 63 | 15 | 0.057 | 5.99 / 6.85 | 0.460 | 0.460 | 16.95 |
| tsunagite-d6-v2 | 72 / 72 | 26 | 0.046 | 5.99 / 6.85 | 0.460 | 0.460 | 17.96 |
| umiyuri-d2-v2 | 0 / 0 | 0 | — | 5.75 / 6.85 | 0.270 | 0.460 | 8.42 |
| umiyuri-d3-v2 | 0 / 0 | 0 | — | 5.99 / 6.85 | 0.287 | 0.460 | 7.83 |
| umiyuri-d4-v2 | 0 / 0 | 0 | — | 6.10 / 6.85 | 0.460 | 0.460 | 16.37 |
| umiyuri-d5-v2 | 4 / 4 | 0 | — | 6.34 / 6.85 | 0.460 | 0.460 | 15.41 |

将快速折返的检查扩大到不同起止按键，含上表的 A–B–A 回击，共 680 组三连。其中 605 组连续换手两次，75 组换手一次，0 组全程同一只手。

## 快速转臂与景深

快速转臂指小臂朝向单帧变化超过 8°。肘部帧差取画面平面位移。最小投影长度和离屏深度还计入帧间采样。离屏深度按相机模型的像素尺度计算，正值表示肘部关节位于玩家一侧。

| 动作 | 快速转臂次数 | 转臂时腕角帧差 P95 (°) | 肘部帧差 P95 (px) | 最短小臂投影 (px) | 最小离屏深度 (px) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 7-wonders-d2-v2 | 0 | — | 13.2 | 46.7 | 62.1 |
| 7-wonders-d3-v2 | 1 | 0.146 | 14.2 | 46.8 | 60.0 |
| 7-wonders-d4-v2 | 124 | 0.460 | 26.9 | 46.7 | 53.5 |
| 7-wonders-d5-v2 | 470 | 0.460 | 41.2 | 46.0 | 52.0 |
| tsunagite-d2-v2 | 0 | — | 15.0 | 46.7 | 60.9 |
| tsunagite-d3-v2 | 2 | 0.147 | 18.9 | 46.9 | 59.2 |
| tsunagite-d4-v2 | 180 | 0.460 | 29.7 | 32.2 | 53.1 |
| tsunagite-d5-v2 | 411 | 0.460 | 40.2 | 38.4 | 51.9 |
| tsunagite-d6-v2 | 645 | 0.460 | 46.0 | 39.2 | 50.5 |
| umiyuri-d2-v2 | 2 | 0.154 | 12.1 | 46.9 | 61.8 |
| umiyuri-d3-v2 | 0 | — | 19.6 | 46.9 | 59.3 |
| umiyuri-d4-v2 | 27 | 0.450 | 22.1 | 45.9 | 53.8 |
| umiyuri-d5-v2 | 124 | 0.460 | 31.1 | 46.9 | 53.4 |

按动作文件的离面曲线单独复核 8,623 个接触，掌心到机台平面的最大距离为 0.000051 px。击打按实际命中时刻取值，保持和滑轨各段检查首尾及区间内所有离面关键点，长星中途允许抬手。

## 连续性与判定点稳定性

每帧检查参数全幅变化与掌心位移。投影误差比较 Core 掌心顶点和送往 WebGL 的顶点。附加动作影响取同一帧关闭表情和腕部姿态等通道后，掌心坐标变化的最大绝对值。腰部和下蹲保留配套的手臂补偿。

| 动作 | 时长 (s) | 采样时刻数 | 最大参数帧差 | 最大掌心帧差 (px) | 投影误差 (px) | 附加动作影响 (px) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 7-wonders-d2-v2 | 153.214375 | 21,980 | 24.80% | 57.56 | 0.000026 | 0.0000 |
| 7-wonders-d3-v2 | 153.214375 | 25,963 | 24.81% | 48.42 | 0.000026 | 0.0000 |
| 7-wonders-d4-v2 | 153.214375 | 39,553 | 32.33% | 163.29 | 0.000026 | 0.0000 |
| 7-wonders-d5-v2 | 153.214375 | 48,408 | 36.21% | 240.57 | 0.000026 | 0.0000 |
| tsunagite-d2-v2 | 171.463208 | 24,879 | 24.72% | 51.95 | 0.000026 | 0.0000 |
| tsunagite-d3-v2 | 171.463208 | 25,539 | 24.73% | 52.02 | 0.000026 | 0.0000 |
| tsunagite-d4-v2 | 171.463208 | 55,383 | 32.05% | 135.68 | 0.000026 | 0.0000 |
| tsunagite-d5-v2 | 171.463208 | 52,957 | 32.17% | 189.13 | 0.000026 | 0.0000 |
| tsunagite-d6-v2 | 171.463208 | 60,792 | 37.87% | 241.44 | 0.000026 | 0.0000 |
| umiyuri-d2-v2 | 137.321125 | 16,219 | 24.56% | 41.10 | 0.000026 | 0.0000 |
| umiyuri-d3-v2 | 137.321125 | 18,394 | 24.65% | 43.64 | 0.000026 | 0.0000 |
| umiyuri-d4-v2 | 137.321125 | 22,634 | 29.74% | 75.86 | 0.000026 | 0.0000 |
| umiyuri-d5-v2 | 137.321125 | 44,474 | 27.58% | 123.45 | 0.000026 | 0.0000 |

## 原生模型回放对照

有 13 份当前版本的对照记录，13 份通过。独立的 Cubism Core 实例按时间顺序读取动作参数，逐帧比较 121,172 帧的可见顶点和蒙版，另选 39 帧做整图比较，差异像素共 0 个。

对照的是原生模式，关闭物理、自动眨眼及其他叠加动作。机台模式另做尺寸投影。这里未运行第三方播放器。

| 动作 | 帧数 | 掌心采样时刻 | 掌心最大偏差 (px) | 顶点最大偏差 (px) | 原生对照 |
| --- | ---: | ---: | ---: | ---: | --- |
| 7-wonders-d2-v2 | 9,193 | 16,141 | 0.00000 | 0.00000 | [通过](evidence/7-wonders-d2-v2/native.json) |
| 7-wonders-d3-v2 | 9,193 | 17,371 | 0.00000 | 0.00000 | [通过](evidence/7-wonders-d3-v2/native.json) |
| 7-wonders-d4-v2 | 9,193 | 23,361 | 0.00000 | 0.00000 | [通过](evidence/7-wonders-d4-v2/native.json) |
| 7-wonders-d5-v2 | 9,193 | 28,890 | 0.00000 | 0.00000 | [通过](evidence/7-wonders-d5-v2/native.json) |
| tsunagite-d2-v2 | 10,288 | 18,399 | 0.00000 | 0.00000 | [通过](evidence/tsunagite-d2-v2/native.json) |
| tsunagite-d3-v2 | 10,288 | 18,638 | 0.00000 | 0.00000 | [通过](evidence/tsunagite-d3-v2/native.json) |
| tsunagite-d4-v2 | 10,288 | 30,644 | 0.00000 | 0.00000 | [通过](evidence/tsunagite-d4-v2/native.json) |
| tsunagite-d5-v2 | 10,288 | 29,722 | 0.00000 | 0.00000 | [通过](evidence/tsunagite-d5-v2/native.json) |
| tsunagite-d6-v2 | 10,288 | 31,521 | 0.00000 | 0.00000 | [通过](evidence/tsunagite-d6-v2/native.json) |
| umiyuri-d2-v2 | 8,240 | 13,958 | 0.00000 | 0.00000 | [通过](evidence/umiyuri-d2-v2/native.json) |
| umiyuri-d3-v2 | 8,240 | 14,471 | 0.00000 | 0.00000 | [通过](evidence/umiyuri-d3-v2/native.json) |
| umiyuri-d4-v2 | 8,240 | 16,629 | 0.00000 | 0.00000 | [通过](evidence/umiyuri-d4-v2/native.json) |
| umiyuri-d5-v2 | 8,240 | 24,092 | 0.00000 | 0.00000 | [通过](evidence/umiyuri-d5-v2/native.json) |

## 星星启动

共 511 组滑轨，其中 13 组用 `##` 指明等待秒数。WiFi 的三条线共用一个启动时刻，双掌各负责一侧。按实际用手检查 521 条轨迹，提前起划 0 条。错位延迟从谱面启动时刻算起。

同手击打星头后，空闲不超过 1.2 秒且无需再次拍键就可起划的情况共 196 次。回放时按 60 Hz 取 5,027 个掌心位置，距原键中心最多 0.057 px。另有击打、另一条轨迹占手或换手时，允许手离开原键。

另有 22 次同手拍划。星头和起划处的 TAP 分别验收，两次击打之间掌心离键最远 55.0 px。

星头、轨道和移动星标逐条核对。普通蓝色 267 条、双押金色 193 条、绝赞橙红色 71 条，含 WiFi 各分轨。轨道被提前擦过的时段另查 136 次绘制，移动星标始终使用谱面时钟。

[三种星星配色对照](evidence/7-wonders-d5-v2/star-colors.jpg)

浏览器分别绘制独立谱面和叠加画面，逐条检查 531 条可见轨迹（含 WiFi 中线）。共抽查 7,902 次，其中 3,186 次在启动前。另有 1,062 次回退到星头前 1 ms，检查击打图标与沿轨星星的切换。等待中星星最大转角为 0.000000 rad。与独立插值相比，星星绘制中心最大偏差为 0.000028 px，剩余轨迹起点最大偏差为 0.000008 px。这里比较 Canvas 绘制坐标，掌心误差单独统计。

逐谱绘制记录　[7-wonders-d2-v2](evidence/7-wonders-d2-v2/launches.json) · [7-wonders-d3-v2](evidence/7-wonders-d3-v2/launches.json) · [7-wonders-d4-v2](evidence/7-wonders-d4-v2/launches.json) · [7-wonders-d5-v2](evidence/7-wonders-d5-v2/launches.json) · [tsunagite-d2-v2](evidence/tsunagite-d2-v2/launches.json) · [tsunagite-d3-v2](evidence/tsunagite-d3-v2/launches.json) · [tsunagite-d4-v2](evidence/tsunagite-d4-v2/launches.json) · [tsunagite-d5-v2](evidence/tsunagite-d5-v2/launches.json) · [tsunagite-d6-v2](evidence/tsunagite-d6-v2/launches.json) · [umiyuri-d2-v2](evidence/umiyuri-d2-v2/launches.json) · [umiyuri-d3-v2](evidence/umiyuri-d3-v2/launches.json) · [umiyuri-d4-v2](evidence/umiyuri-d4-v2/launches.json) · [umiyuri-d5-v2](evidence/umiyuri-d5-v2/launches.json)

[逐条起划记录（CSV）](SLIDES.csv)含 521 条计分轨迹。等待从谱面星头时刻算起，错位延迟从星星启动时刻算起。`passes` 记录实际触屏区间，`handoffs` 列出分支交换时刻。R、L 分别表示角色右手和左手，起止时刻以音频起点为零。

### 谱面指定的等待秒数

启动 `pnpm preview` 后，点击曲目可定位星头。

| 曲目 | 谱面记号 | 星头 (s) | 等待 (ms) | 星星启动 (s) | 手起划 (s) | 终点 (s) | 击打 → 起划 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| [tsunagite-d3-v2](http://127.0.0.1:4173/?song=tsunagite-d3-v2&inspect=launch&t=87.60928817778682) | `1q4[0.3378##1.6892]` | 87.6093 | 337.8 | 87.9471 | 87.9471 | 89.6363 | R → R |
| [tsunagite-d3-v2](http://127.0.0.1:4173/?song=tsunagite-d3-v2&inspect=launch&t=90.31199088048953) | `5-8[0.3378##1.0135]` | 90.3120 | 337.8 | 90.6498 | 90.6498 | 91.6633 | R → R |
| [tsunagite-d4-v2](http://127.0.0.1:4173/?song=tsunagite-d4-v2&inspect=launch&t=2.7027027027027026) | `4x>5[0.6757##7.014]` | 2.7027 | 675.7 | 3.3784 | 3.3784 | 10.3924 | L → L |
| [tsunagite-d4-v2](http://127.0.0.1:4173/?song=tsunagite-d4-v2&inspect=launch&t=2.7238175675675675) | `5x<4[0.6784##6.9902]` | 2.7238 | 678.4 | 3.4022 | 3.4022 | 10.3924 | R → R |
| [tsunagite-d4-v2](http://127.0.0.1:4173/?song=tsunagite-d4-v2&inspect=launch&t=156.19036925886672) | `2<1<8<7<6>5>4>3>2[0.3378##3.5637]` | 156.1904 | 337.8 | 156.5282 | 156.5682 | 160.0919 | L → L |
| [tsunagite-d5-v2](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=launch&t=2.7027027027027026) | `6<6[0.6757##4.2255]` | 2.7027 | 675.7 | 3.3784 | 3.3784 | 7.6039 | R → R |
| [tsunagite-d5-v2](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=launch&t=10.39237206749897) | `8<5[0.8721##0.1689]` | 10.3924 | 872.1 | 11.2645 | 11.2645 | 11.4334 | R → R |
| [tsunagite-d5-v2](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=launch&t=42.34554617183586) | `5<1[0.6757##0.7614]` | 42.3455 | 675.7 | 43.0212 | 43.0212 | 43.7826 | R → L |
| [tsunagite-d5-v2](http://127.0.0.1:4173/?song=tsunagite-d5-v2&inspect=launch&t=43.02122184751154) | `1s5[0.7614##1.3792]` | 43.0212 | 761.4 | 43.7826 | 43.8006 | 45.1618 | R → L |
| [tsunagite-d6-v2](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=launch&t=2.7027027027027026) | `8<8[0.6757##4.2255]` | 2.7027 | 675.7 | 3.3784 | 3.3784 | 7.6039 | R → R |
| [tsunagite-d6-v2](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=launch&t=10.39237206749897) | `8<5[0.8721##0.1689]` | 10.3924 | 872.1 | 11.2645 | 11.2645 | 11.4334 | R → R |
| [tsunagite-d6-v2](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=launch&t=44.3813770830212) | `1>4[1.1671##0.1689]` | 44.3814 | 1167.1 | 45.5485 | 45.5485 | 45.7174 | L → L |
| [tsunagite-d6-v2](http://127.0.0.1:4173/?song=tsunagite-d6-v2&inspect=launch&t=102.13631520481506) | `8-4[1.3514##0.1689]b` | 102.1363 | 1351.4 | 103.4877 | 103.4877 | 103.6566 | R → R |

## 待机与避让

按单手统计，超过 1.2 秒的空档共 444 段。其中 439 段停在 6–7 或 2–3 键之间，5 段选用相邻的框中点。从实测击打和滑轨时钟恢复空档，去掉回框、出手各 0.48 秒的行程后按 60 Hz 取样。

落掌 46,902 帧，偏离停靠点最多 0.084 px。另有 1,577 帧抬手，包括避让和休息手势。计入抬手帧，待机掌心到最近按键或触摸中心的最小距离为 46.29 px，两掌最小间距为 131.95 px。

## 肩袖连接

逐帧检查 121,172 帧。在关节周围 240 × 240 px 范围内，以半分辨率分别绘制肩盖与袖面。两层不透明度同时达到 128/255 的像素记为重叠，重叠数为零时记为分离。左右以观众看到的画面为准。该检查仅评估两块衣料的连接。

| 动作 | 帧数 | 分离帧数 左 / 右 | 最少重叠像素 左 / 右 | 报告 |
| --- | ---: | ---: | ---: | --- |
| 7-wonders-d2-v2 | 9,193 | 0 / 0 | 110 / 111 | [通过](evidence/7-wonders-d2-v2/shoulders.json) |
| 7-wonders-d3-v2 | 9,193 | 0 / 0 | 110 / 104 | [通过](evidence/7-wonders-d3-v2/shoulders.json) |
| 7-wonders-d4-v2 | 9,193 | 0 / 0 | 103 / 84 | [通过](evidence/7-wonders-d4-v2/shoulders.json) |
| 7-wonders-d5-v2 | 9,193 | 0 / 0 | 99 / 75 | [通过](evidence/7-wonders-d5-v2/shoulders.json) |
| tsunagite-d2-v2 | 10,288 | 0 / 0 | 109 / 107 | [通过](evidence/tsunagite-d2-v2/shoulders.json) |
| tsunagite-d3-v2 | 10,288 | 0 / 0 | 108 / 102 | [通过](evidence/tsunagite-d3-v2/shoulders.json) |
| tsunagite-d4-v2 | 10,288 | 0 / 0 | 106 / 79 | [通过](evidence/tsunagite-d4-v2/shoulders.json) |
| tsunagite-d5-v2 | 10,288 | 0 / 0 | 100 / 78 | [通过](evidence/tsunagite-d5-v2/shoulders.json) |
| tsunagite-d6-v2 | 10,288 | 0 / 0 | 101 / 77 | [通过](evidence/tsunagite-d6-v2/shoulders.json) |
| umiyuri-d2-v2 | 8,240 | 0 / 0 | 115 / 113 | [通过](evidence/umiyuri-d2-v2/shoulders.json) |
| umiyuri-d3-v2 | 8,240 | 0 / 0 | 105 / 100 | [通过](evidence/umiyuri-d3-v2/shoulders.json) |
| umiyuri-d4-v2 | 8,240 | 0 / 0 | 108 / 83 | [通过](evidence/umiyuri-d4-v2/shoulders.json) |
| umiyuri-d5-v2 | 8,240 | 0 / 0 | 101 / 80 | [通过](evidence/umiyuri-d5-v2/shoulders.json) |

## 画面抽查

[17 连内外键](evidence/tsunagite-d6-v2/jacks.jpg) · [触摸接双星](evidence/tsunagite-d6-v2/touch-feed.jpg) · [7 键到 4 键连续六帧](evidence/tsunagite-d6-v2/crossing.jpg) · [双弧交点](evidence/tsunagite-d6-v2/handoff.jpg) · [4、5 键肩肘姿势](evidence/umiyuri-d5-v2/low-keys.jpg) · [双押定位](evidence/umiyuri-d5-v2/low-guide.jpg) · [一拍启动](evidence/7-wonders-d5-v2/launch.jpg) · [WiFi 错位标时](evidence/7-wonders-d5-v2/launch-guide.jpg) · [显式等待](evidence/tsunagite-d6-v2/launch.jpg) · [独立谱面等待](evidence/tsunagite-d6-v2/launch-guide.jpg) · [肘、腕与掌心](evidence/tsunagite-d6-v2/wrist.jpg) · [重心与掌心](evidence/tsunagite-d6-v2/posture.jpg) · [回框与避让](evidence/tsunagite-d6-v2/rest.jpg) · [早期肩袖对照](evidence/7-wonders-d5-v2/shoulder-pilot.jpg) · [快速交互](evidence/7-wonders-d5-v2/trill.jpg) · [WiFi 双手展开](evidence/7-wonders-d5-v2/fan.jpg) · [中心扫键与双滑起划](evidence/7-wonders-d5-v2/clock.jpg) · [星星错位](evidence/tsunagite-d6-v2/late-slide.jpg) · [七点扫键](evidence/7-wonders-d5-v2/contacts.jpg) · [五点扫键](evidence/tsunagite-d6-v2/contacts.jpg)

关闭身体动作和表情后独立重算，3,447 个接触的手序及时间一致，击打和持续段首尾的掌心位置最大差值为 0.039 px。计入所有实际保持与滑动采样，最大差值为 52.478 px。[身体联动对照](evidence/posture-comparison-v2.json)

## 起划时间对照

按原谱时钟重新生成后，8 张谱面的动作文件完全相同，另有 5 张分别回放了两种手序。下表均按原谱跟随 → 允许错位排列。两次回放使用相同的单帧位移上限。[对照数据](evidence/slide-clock-comparison-v2.json)

| 动作 | 交替回击组数 | 固定帧漏采 | 最大掌心帧差 (px) | 回放验收 |
| --- | ---: | ---: | ---: | --- |
| 7-wonders-d4-v2 | 82 / 82 → 82 / 82 | 0 → 0 | 163.29 → 163.29 | 未通过 → 通过 |
| 7-wonders-d5-v2 | 115 / 115 → 115 / 115 | 3 → 3 | 339.54 → 240.57 | 未通过 → 通过 |
| tsunagite-d4-v2 | 27 / 27 → 27 / 27 | 6 → 2 | 194.36 → 135.68 | 通过 → 通过 |
| tsunagite-d5-v2 | 63 / 63 → 63 / 63 | 11 → 4 | 210.40 → 189.13 | 未通过 → 通过 |
| tsunagite-d6-v2 | 53 / 72 → 72 / 72 | 17 → 10 | 241.44 → 241.44 | 未通过 → 通过 |

《7 Wonders》按原谱起划时，58.750 秒处掌心单帧位移超过 260.22 px 上限，因此该对照动作未通过。
