# 手元验收记录 · 15nene_unit

切换模型　[v2_15nene_unit](RESULTS.md)

Chrome 运行 Cubism Core 并用 WebGL 2 回放。13 / 13 份动作通过默认检查。计入帧间扫键、内外键纵连、WiFi 双手展开、错位划动和双弧交点换手后，**8,623 / 8,623 个接触命中**。最大位置误差 **1.782 px**，最大时间偏差 **16.567 ms**，其中 31 个接触超过 8 ms 的目标。

- **内外键纵连**　同号内屏 A 区和外键均可计分。若固定要求外键中心，17 次内屏击打超出 24 px。
- **快速交互**　共识别 363 个快速往返三连击，其中 363 个使用左右手交替。长交互中的三连击允许重叠。
- **星星错位**　55 条轨迹推迟起划，保留完整路径和终点时刻。若按原谱滑轨时钟逐时检查，55 条轨迹超出 24 px。起划延迟单列，未并入击打时间误差。
- **帧间扫键**　仅看 60 FPS 视频帧会漏采 18 个接触。按两只手、24 px 容差和单帧最多移动一个相邻键弦长估算，至少 14 个接触无法在固定帧上同时满足条件。若要求远离触摸组的实体按键也都在固定帧上命中，漏采下限为 18 个。

以上是本工具的判定结果。目标轨迹与时间窗取自谱面，实际手序和误差从磁盘动作回放测得。街机未参与计分。详见[方法与复现命令](../README.md)。

## 命中与覆盖

瞬时击打允许偏差 ±1 帧。保持按 240 Hz 检查，滑轨按 480 Hz 检查，另含每个折点及首尾。保持和滑轨固定用手，唯一允许换手的位置为同步镜像双弧的公共折点。WiFi 两边各计一条，中线误差仅作诊断。位置按采样点统计，时间按接触统计。

| 动作 | 接触 | 命中率 | 位置 P95 / 最大 (px) | 最大时间偏差 (ms) | 超过 8 ms | 固定帧漏采 | 报告 | 截图 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| [7-wonders-d2](7-wonders-d2.motion3.json) | 262 | 100.00% | 0.457 / 0.602 | 7.900 | 0 | 0 | [通过](evidence/7-wonders-d2/report.json) | [叠加](evidence/7-wonders-d2/slide.jpg) · [谱面](evidence/7-wonders-d2/chart.jpg) |
| [7-wonders-d3](7-wonders-d3.motion3.json) | 356 | 100.00% | 0.471 / 0.605 | 0.000 | 0 | 0 | [通过](evidence/7-wonders-d3/report.json) | [叠加](evidence/7-wonders-d3/slide.jpg) · [谱面](evidence/7-wonders-d3/chart.jpg) |
| [7-wonders-d4](7-wonders-d4.motion3.json) | 704 | 100.00% | 0.496 / 0.725 | 7.900 | 0 | 0 | [通过](evidence/7-wonders-d4/report.json) | [叠加](evidence/7-wonders-d4/wifi.jpg) · [谱面](evidence/7-wonders-d4/chart.jpg) |
| [7-wonders-d5](7-wonders-d5.motion3.json) | 1,286 | 100.00% | 0.492 / 1.020 | 16.567 | 6 | 3 | [通过](evidence/7-wonders-d5/report.json) | [叠加](evidence/7-wonders-d5/wifi.jpg) · [谱面](evidence/7-wonders-d5/chart.jpg) |
| [tsunagite-d2](tsunagite-d2.motion3.json) | 344 | 100.00% | 0.455 / 0.626 | 15.976 | 1 | 0 | [通过](evidence/tsunagite-d2/report.json) | [叠加](evidence/tsunagite-d2/slide.jpg) · [谱面](evidence/tsunagite-d2/chart.jpg) |
| [tsunagite-d3](tsunagite-d3.motion3.json) | 539 | 100.00% | 0.512 / 0.659 | 0.000 | 0 | 0 | [通过](evidence/tsunagite-d3/report.json) | [叠加](evidence/tsunagite-d3/slide.jpg) · [谱面](evidence/tsunagite-d3/chart.jpg) |
| [tsunagite-d4](tsunagite-d4.motion3.json) | 747 | 100.00% | 0.499 / 1.782 | 13.342 | 1 | 0 | [通过](evidence/tsunagite-d4/report.json) | [叠加](evidence/tsunagite-d4/wifi.jpg) · [谱面](evidence/tsunagite-d4/chart.jpg) |
| [tsunagite-d5](tsunagite-d5.motion3.json) | 1,201 | 100.00% | 0.492 / 1.641 | 16.567 | 8 | 4 | [通过](evidence/tsunagite-d5/report.json) | [叠加](evidence/tsunagite-d5/wifi.jpg) · [谱面](evidence/tsunagite-d5/chart.jpg) |
| [tsunagite-d6](tsunagite-d6.motion3.json) | 1,402 | 100.00% | 0.490 / 1.641 | 16.567 | 15 | 11 | [通过](evidence/tsunagite-d6/report.json) | [叠加](evidence/tsunagite-d6/wifi.jpg) · [谱面](evidence/tsunagite-d6/chart.jpg) |
| [umiyuri-d2](umiyuri-d2.motion3.json) | 180 | 100.00% | 0.477 / 0.549 | 0.000 | 0 | 0 | [通过](evidence/umiyuri-d2/report.json) | [叠加](evidence/umiyuri-d2/slide.jpg) · [谱面](evidence/umiyuri-d2/chart.jpg) |
| [umiyuri-d3](umiyuri-d3.motion3.json) | 380 | 100.00% | 0.494 / 0.635 | 0.000 | 0 | 0 | [通过](evidence/umiyuri-d3/report.json) | [叠加](evidence/umiyuri-d3/slide.jpg) · [谱面](evidence/umiyuri-d3/chart.jpg) |
| [umiyuri-d4](umiyuri-d4.motion3.json) | 463 | 100.00% | 0.496 / 0.625 | 0.000 | 0 | 0 | [通过](evidence/umiyuri-d4/report.json) | [叠加](evidence/umiyuri-d4/slide.jpg) · [谱面](evidence/umiyuri-d4/chart.jpg) |
| [umiyuri-d5](umiyuri-d5.motion3.json) | 759 | 100.00% | 0.492 / 0.752 | 0.000 | 0 | 0 | [通过](evidence/umiyuri-d5/report.json) | [叠加](evidence/umiyuri-d5/slide.jpg) · [谱面](evidence/umiyuri-d5/chart.jpg) |

## 各类音符的实测误差

| 判定类型 | 接触数 | 漏判 | 位置最大 (px) | 时间最大 (ms) | 超过 8 ms | 固定帧漏采 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tap | 6,658 | 0 | 0.659 | 16.567 | 1 | 0 |
| Hold | 505 | 0 | 0.657 | 0.000 | 0 | 0 |
| 星头 | 496 | 0 | 0.608 | 0.000 | 0 | 0 |
| 滑轨 | 501 | 0 | 0.794 | 0.000 | 0 | 0 |
| WiFi 两侧 | 20 | 0 | 0.633 | 0.000 | 0 | 0 |
| Touch | 426 | 0 | 1.782 | 16.567 | 29 | 18 |
| Touch Hold | 17 | 0 | 0.650 | 14.286 | 1 | 0 |

超过 8 ms 的 31 个接触都来自同时要求三个或更多点的 15 组扫键。每组的用手、谱面时刻、命中时刻和固定帧误差见对应报告的 `outside_target`。

## 手法调整前后

用相同模型和相机分别回放调整前后的动作。按各版实际手序统计同侧 4、5 键，因此两版纳入的接触数可能不同。大臂偏角与小臂投影取中位数。[逐曲对照数据](evidence/technique.json)

| 最高难度 | 同侧接触次数 | 大臂偏角 | 小臂投影 (px) |
| --- | ---: | ---: | ---: |
| tsunagite-d6 | 291 → 294 | 29.0° → 10.9° | 145.8 → 63.8 |
| umiyuri-d5 | 163 → 163 | 35.1° → 10.8° | 178.5 → 72.9 |
| 7-wonders-d5 | 204 → 204 | 30.7° → 11.2° | 149.7 → 60.4 |

《系ぎて》49.77 秒的双弧，实划从 343.6 ms 延长到 1334.0 ms。下表只看 120.72–123.51 秒的五组短双星。每档重新采样掌心和肘部，取触摸前 50 ms 到滑轨结束后 50 ms 内的峰值。速率变化只比较相邻帧的移动距离，加速度还计入移动方向的变化。各行以该档的帧间隔计算。

| 60 FPS 播放速度 | 原曲采样频率 | 掌心单帧移动 (px) | 掌心速率变化 (px/帧) | 掌心加速度 (px/帧²) | 肘部加速度 (px/帧²) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1× | 60 Hz | 201.3 → 205.4 | 149.5 → 106.0 | 175.5 → 145.1 | 179.6 → 150.2 |
| 0.5× | 120 Hz | 102.0 → 104.0 | 94.3 → 83.3 | 99.7 → 98.2 | 110.7 → 97.1 |
| 0.25× | 240 Hz | 51.4 → 52.2 | 43.1 → 36.7 | 68.0 → 49.6 | 68.2 → 50.6 |

## 内外键纵连

5 组共 33 击，按原谱时刻交替击打同号内屏 A 区和外键。若仅接受原外键中心 24 px 内的落点，17 击会超界。中间各拍同时检查上一只手相对前一击的平面位移和离开屏幕的深度，首尾不计回弹。R、L 分别指角色右手和左手。点击起点可在本地预览逐击查看。

| 动作 | 起点 → 终点 (s) | 手序 | 落点 | 最大误差 (px) | 最近显示帧最大误差 (px) | 最小回弹 平面 / 深度 (px) | 最小掌距 (px) | 60 FPS 可辨 |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| tsunagite-d6 | [36.2645](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=jack&t=36.26446509075488&rate=0.25) → 36.4334 | `RLRL` | 8 / A8 | 0.42 | 9.65 | 67.5 / 54.0 | 84.9 | 是 |
| tsunagite-d6 | [37.2780](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=jack&t=37.27797860426844&rate=0.25) → 37.4469 | `LRLR` | 1 / A1 | 0.41 | 6.93 | 67.7 / 54.0 | 86.9 | 是 |
| tsunagite-d6 | [38.9672](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=jack&t=38.967167793457676&rate=0.25) → 39.1361 | `LRLR` | 1 / A1 | 0.38 | 13.10 | 67.3 / 54.0 | 82.8 | 是 |
| tsunagite-d6 | [39.9807](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=jack&t=39.980681306971235&rate=0.25) → 40.1496 | `RLRL` | 8 / A8 | 0.43 | 7.89 | 67.5 / 54.0 | 86.8 | 是 |
| tsunagite-d6 | [124.0958](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=jack&t=124.09577466427446&rate=0.25) → 124.7715 | `RLRLRLRLRLRLRLRLR` | A1 / 1 | 0.38 | 10.32 | 67.4 / 54.0 | 86.8 | 是 |

在 tsunagite-d6 第 7446–7486 帧（从 0 开始），17 击各自落在不同的最近显示帧。最大掌心误差 10.32 px。中间每拍，另一手相对上一次击打画面至少移开 61.6 px，离面至少 49.3 px。

## 触摸接滑轨

按同一组触摸与滑轨的起止时刻汇总。谱面时长从星星启动算起，实际时长从手起划算起，保留谱面终点。速度倍数按同一路程的平均速度计算。峰值取起止前后各延伸 50 ms 的 60 FPS 画面，追踪起划手，计算每帧移动距离和相邻两帧移动距离之差的绝对值。加速度取二维位置的二阶差分长度。

| 动作 | 星星启动 (s) | 轨迹 | 谱面时长 (ms) | 最短实划 (ms) | 最高倍速 | 掌心位移 / 变化 (px) | 掌心 / 肘部加速度 (px/帧²) |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 7-wonders-d5 | [58.7500](http://127.0.0.1:4173/?song=7-wonders-d5&inspect=feed&t=58.75000000000027&rate=0.25) | `1-4[8:1]` / `5-8[8:1]` | 178.57 | 138.57 | 1.29× | 171.6 / 151.0 | 151.3 / 70.3 |
| 7-wonders-d5 | [88.9286](http://127.0.0.1:4173/?song=7-wonders-d5&inspect=feed&t=88.92857142857062&rate=0.25) | `6<3[4:1]` | 357.14 | 317.14 | 1.13× | 191.0 / 124.6 | 154.6 / 144.6 |
| 7-wonders-d5 | [93.9286](http://127.0.0.1:4173/?song=7-wonders-d5&inspect=feed&t=93.92857142857045&rate=0.25) | `3>6[4:1]` | 357.14 | 317.14 | 1.13× | 191.0 / 124.6 | 154.6 / 144.6 |
| tsunagite-d4 | [49.7715](http://127.0.0.1:4173/?song=tsunagite-d4&inspect=feed&t=49.77145033994888&rate=0.25) | `4>5[2:1]` | 1351.35 | 1351.35 | 1.00× | 23.4 / 13.0 | 13.1 / 9.2 |
| tsunagite-d4 | [136.5958](http://127.0.0.1:4173/?song=tsunagite-d4&inspect=feed&t=136.59577466427223&rate=0.25) | `5b<8[8:1]` | 168.92 | 129.94 | 1.30× | 135.6 / 81.1 | 95.6 / 78.3 |
| tsunagite-d4 | [137.2715](http://127.0.0.1:4173/?song=tsunagite-d4&inspect=feed&t=137.2714503399479&rate=0.25) | `1b>4[8:1]` | 168.92 | 129.94 | 1.30× | 128.7 / 67.4 | 89.7 / 63.0 |
| tsunagite-d4 | [137.9471](http://127.0.0.1:4173/?song=tsunagite-d4&inspect=feed&t=137.94712601562358&rate=0.25) | `5b<8[8:1]b` | 168.92 | 129.94 | 1.30× | 106.0 / 66.6 | 76.9 / 61.4 |
| tsunagite-d4 | [138.6228](http://127.0.0.1:4173/?song=tsunagite-d4&inspect=feed&t=138.62280169129926&rate=0.25) | `1b>4[8:1]b` | 168.92 | 129.94 | 1.30× | 194.3 / 107.7 | 171.5 / 137.2 |
| tsunagite-d4 | [139.2985](http://127.0.0.1:4173/?song=tsunagite-d4&inspect=feed&t=139.29847736697494&rate=0.25) | `3bv1[8:1]` | 168.92 | 128.92 | 1.31× | 117.8 / 75.5 | 102.1 / 73.9 |
| tsunagite-d4 | [139.9742](http://127.0.0.1:4173/?song=tsunagite-d4&inspect=feed&t=139.9741530426506&rate=0.25) | `7bv5[8:1]` | 168.92 | 128.92 | 1.31× | 258.6 / 154.9 | 290.6 / 251.2 |
| tsunagite-d5 | [49.7715](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=feed&t=49.77145033994884&rate=0.25) | `4>5[2:1]` / `5<4[2:1]` | 1351.35 | 1334.00 | 1.01× | 87.5 / 59.1 | 59.7 / 65.0 |
| tsunagite-d5 | [120.7174](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=feed&t=120.71739628589579&rate=0.25) | `1>4[8:1]` / `8<5[8:1]` | 168.92 | 148.16 | 1.14× | 90.2 / 60.0 | 63.5 / 58.1 |
| tsunagite-d5 | [121.3931](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=feed&t=121.39307196157147&rate=0.25) | `7<4[8:1]` / `8>3[8:1]` | 168.92 | 156.42 | 1.08× | 108.4 / 84.0 | 89.7 / 61.6 |
| tsunagite-d5 | [122.0687](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=feed&t=122.06874763724714&rate=0.25) | `1<6[8:1]` / `2>5[8:1]` | 168.92 | 149.51 | 1.13× | 89.6 / 59.8 | 63.7 / 40.7 |
| tsunagite-d5 | [122.7444](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=feed&t=122.74442331292282&rate=0.25) | `7<4[8:1]` / `8>3[8:1]` | 168.92 | 156.42 | 1.08× | 92.2 / 68.8 | 73.2 / 52.1 |
| tsunagite-d5 | [123.4201](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=feed&t=123.4200989885985&rate=0.25) | `1>4[8:1]` / `8<5[8:1]` | 168.92 | 150.86 | 1.12× | 89.1 / 59.5 | 63.6 / 59.5 |
| tsunagite-d5 | [147.0687](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=feed&t=147.0687476372474&rate=0.25) | `4>6[2:3]` | 2027.03 | 2027.03 | 1.00× | 20.4 / 12.8 | 14.0 / 9.7 |
| tsunagite-d6 | [49.7715](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=49.771450339949105&rate=0.25) | `4>5[2:1]` / `5<4[2:1]` | 1351.35 | 1334.00 | 1.01× | 87.5 / 59.1 | 59.7 / 65.0 |
| tsunagite-d6 | [104.1633](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=104.1633422318421&rate=0.25) | `1b-4[8:1]` | 168.92 | 168.92 | 1.00× | 62.3 / 46.8 | 47.9 / 41.0 |
| tsunagite-d6 | [104.6701](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=104.67009898859885&rate=0.25) | `7b-2[8:1]` | 168.92 | 168.92 | 1.00× | 62.3 / 44.1 | 47.9 / 45.9 |
| tsunagite-d6 | [105.1769](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=105.17685574535561&rate=0.25) | `4b-1[8:1]` | 168.92 | 168.92 | 1.00× | 62.2 / 37.8 | 37.8 / 22.6 |
| tsunagite-d6 | [105.6836](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=105.68361250211237&rate=0.25) | `6b-4-7-3[8:3]` | 506.76 | 466.76 | 1.09× | 70.8 / 42.5 | 106.3 / 93.8 |
| tsunagite-d6 | [106.8660](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=106.8660449345448&rate=0.25) | `1b-6[8:1]` | 168.92 | 168.92 | 1.00× | 62.2 / 48.7 | 48.7 / 47.5 |
| tsunagite-d6 | [107.3728](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=107.37280169130156&rate=0.25) | `4b-1[8:1]` | 168.92 | 168.92 | 1.00× | 62.3 / 39.2 | 39.5 / 27.6 |
| tsunagite-d6 | [107.8796](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=107.87955844805832&rate=0.25) | `6b-1[8:1]` | 168.92 | 168.92 | 1.00× | 62.3 / 39.3 | 43.0 / 36.2 |
| tsunagite-d6 | [120.7174](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=120.71739628589607&rate=0.25) | `1>4[16:1]` / `8<5[16:1]` | 84.46 | 65.70 | 1.29× | 205.4 / 103.7 | 136.0 / 127.1 |
| tsunagite-d6 | [121.3931](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=121.39307196157175&rate=0.25) | `7<4[16:1]` / `8>3[16:1]` | 84.46 | 71.96 | 1.17× | 188.0 / 98.9 | 141.9 / 150.2 |
| tsunagite-d6 | [122.0687](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=122.06874763724743&rate=0.25) | `1<6[16:1]` / `2>5[16:1]` | 84.46 | 67.05 | 1.26× | 201.4 / 92.8 | 132.3 / 142.0 |
| tsunagite-d6 | [122.7444](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=122.7444233129231&rate=0.25) | `1>4[16:1]` / `8<5[16:1]` | 84.46 | 71.96 | 1.17× | 187.9 / 106.0 | 145.1 / 96.1 |
| tsunagite-d6 | [123.4201](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=123.42009898859878&rate=0.25) | `4>1[16:1]` / `5<8[16:1]` | 84.46 | 68.40 | 1.23× | 197.5 / 85.6 | 129.1 / 110.5 |

- [tsunagite-d5 · 50.4589 s](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=feed&t=50.45893983460493&rate=0.25)　镜像双弧同时经过一个公共折点，双手在此交换后半段。起划 49.7888 s，收尾 51.1228 s。
- [tsunagite-d6 · 50.4589 s](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=feed&t=50.45893983460519&rate=0.25)　镜像双弧同时经过一个公共折点，双手在此交换后半段。起划 49.7888 s，收尾 51.1228 s。

## 4、5 键的肩肘姿势

统计实测落掌、长按起点和滑轨终点。大臂相对竖直向下的绝对偏角和肘至腕投影长度均取中位数。同侧为角色左手打 4、右手打 5，跨身击打单列。点击动作名从第一次低键开始逐拍查看。每个接触的时间、键号、手别和测量值见逐谱报告的 `low_reaches`。

| 动作 | 同侧 4 键 次数 / 角度 / 小臂 | 同侧 5 键 次数 / 角度 / 小臂 | 跨身 次数 / 角度 / 小臂 |
| --- | ---: | ---: | ---: |
| [7-wonders-d2](http://127.0.0.1:4173/?song=7-wonders-d2&inspect=low&t=18.928571428571434&wrists=1&rate=0.25) | 11 / 10.3° / 85.4 px | 13 / 10.4° / 84.1 px | 33 / 9.7° / 232.3 px |
| [7-wonders-d3](http://127.0.0.1:4173/?song=7-wonders-d3&inspect=low&t=8.928571428571429&wrists=1&rate=0.25) | 11 / 10.4° / 80.0 px | 10 / 10.7° / 71.9 px | 60 / 9.2° / 230.6 px |
| [7-wonders-d4](http://127.0.0.1:4173/?song=7-wonders-d4&inspect=low&t=7.142857142857143&wrists=1&rate=0.25) | 40 / 11.5° / 62.0 px | 35 / 11.3° / 60.0 px | 92 / 8.6° / 229.1 px |
| [7-wonders-d5](http://127.0.0.1:4173/?song=7-wonders-d5&inspect=low&t=3.7053571428571432&wrists=1&rate=0.25) | 95 / 11.2° / 58.9 px | 109 / 11.2° / 60.7 px | 135 / 6.7° / 223.0 px |
| [tsunagite-d2](http://127.0.0.1:4173/?song=tsunagite-d2&inspect=low&t=18.02122184751155&wrists=1&rate=0.25) | 32 / 10.2° / 86.5 px | 23 / 10.3° / 78.9 px | 20 / 9.4° / 232.1 px |
| [tsunagite-d3](http://127.0.0.1:4173/?song=tsunagite-d3&inspect=low&t=2.7027027027027026&wrists=1&rate=0.25) | 29 / 10.2° / 88.0 px | 30 / 10.3° / 87.1 px | 53 / 8.9° / 228.0 px |
| [tsunagite-d4](http://127.0.0.1:4173/?song=tsunagite-d4&inspect=low&t=2.7027027027027026&wrists=1&rate=0.25) | 75 / 10.8° / 79.0 px | 75 / 11.0° / 70.1 px | 58 / 7.7° / 236.0 px |
| [tsunagite-d5](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=low&t=2.7238175675675675&wrists=1&rate=0.25) | 98 / 10.6° / 63.6 px | 104 / 11.0° / 62.0 px | 93 / 6.5° / 223.6 px |
| [tsunagite-d6](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=low&t=9.630950747702016&wrists=1&rate=0.25) | 147 / 10.9° / 63.4 px | 147 / 10.9° / 64.5 px | 109 / 5.9° / 220.4 px |
| [umiyuri-d2](http://127.0.0.1:4173/?song=umiyuri-d2&inspect=low&t=14.0&wrists=1&rate=0.25) | 18 / 10.3° / 85.0 px | 21 / 10.3° / 85.0 px | 12 / 9.4° / 229.7 px |
| [umiyuri-d3](http://127.0.0.1:4173/?song=umiyuri-d3&inspect=low&t=4.0&wrists=1&rate=0.25) | 40 / 10.3° / 77.7 px | 36 / 10.3° / 75.7 px | 38 / 9.1° / 231.2 px |
| [umiyuri-d4](http://127.0.0.1:4173/?song=umiyuri-d4&inspect=low&t=3.0&wrists=1&rate=0.25) | 50 / 10.8° / 69.7 px | 50 / 10.8° / 72.1 px | 35 / 9.6° / 238.5 px |
| [umiyuri-d5](http://127.0.0.1:4173/?song=umiyuri-d5&inspect=low&t=2.0&wrists=1&rate=0.25) | 81 / 10.8° / 74.2 px | 82 / 10.8° / 70.9 px | 76 / 6.8° / 236.5 px |

- 同侧 4 键共 727 次，大臂偏角中位数 10.6°，P95 为 14.6°，最大 23.2°。
- 同侧 5 键共 735 次，大臂偏角中位数 10.7°，P95 为 14.9°，最大 27.6°。
- 跨身 4、5 键共 814 次，大臂偏角中位数 7.5°，P95 为 11.4°，最大 15.7°。

## 手序与手腕

腕角取肘至腕和腕至掌心两条向量的夹角。帧差取相邻展示帧的有符号角度变化绝对值。快速移动指该手单帧位移超过 40 px。掌向转动是手掌在画面中的绝对转角。单位均为度。

| 动作 | 交替 / 三连击 | 错位轨迹 | 错位尾点最大误差 (px) | 腕角 P95 / 最大 | 快移腕角帧差 P95 | 最大腕角帧差 | 最大掌向转动 / 帧 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 7-wonders-d2 | 0 / 0 | 0 | — | 5.72 / 5.86 | 0.052 | 0.255 | 8.24 |
| 7-wonders-d3 | 0 / 0 | 0 | — | 5.58 / 5.84 | 0.267 | 0.271 | 11.06 |
| 7-wonders-d4 | 82 / 82 | 0 | — | 5.81 / 6.03 | 0.359 | 0.436 | 16.32 |
| 7-wonders-d5 | 115 / 115 | 12 | 0.445 | 5.86 / 6.11 | 0.351 | 0.409 | 16.41 |
| tsunagite-d2 | 0 / 0 | 0 | — | 5.76 / 5.89 | 0.268 | 0.268 | 8.26 |
| tsunagite-d3 | 0 / 0 | 0 | — | 5.69 / 5.87 | 0.260 | 0.277 | 8.42 |
| tsunagite-d4 | 27 / 27 | 7 | 0.541 | 5.80 / 6.17 | 0.326 | 0.383 | 16.06 |
| tsunagite-d5 | 63 / 63 | 15 | 0.507 | 5.82 / 6.04 | 0.343 | 0.430 | 16.12 |
| tsunagite-d6 | 72 / 72 | 21 | 0.523 | 5.85 / 6.11 | 0.356 | 0.447 | 15.99 |
| umiyuri-d2 | 0 / 0 | 0 | — | 5.72 / 5.84 | 0.271 | 0.271 | 8.08 |
| umiyuri-d3 | 0 / 0 | 0 | — | 5.77 / 5.90 | 0.275 | 0.275 | 8.43 |
| umiyuri-d4 | 0 / 0 | 0 | — | 5.82 / 6.15 | 0.343 | 0.361 | 15.63 |
| umiyuri-d5 | 4 / 4 | 0 | — | 5.84 / 6.14 | 0.346 | 0.399 | 13.62 |

将快速折返的检查扩大到不同起止按键，含上表的 A–B–A 回击，共 664 组三连。其中 594 组连续换手两次，70 组换手一次，0 组全程同一只手。

## 快速转臂与景深

快速转臂指小臂朝向单帧变化超过 8°。肘部帧差取画面平面位移。最小投影长度和离屏深度还计入帧间采样。离屏深度按相机模型的像素尺度计算，正值表示肘部关节位于玩家一侧。

| 动作 | 快速转臂次数 | 转臂时腕角帧差 P95 (°) | 肘部帧差 P95 (px) | 最短小臂投影 (px) | 最小离屏深度 (px) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 7-wonders-d2 | 1 | 0.166 | 12.6 | 45.9 | 65.2 |
| 7-wonders-d3 | 13 | 0.166 | 14.1 | 44.8 | 61.7 |
| 7-wonders-d4 | 109 | 0.435 | 27.2 | 45.0 | 52.0 |
| 7-wonders-d5 | 342 | 0.374 | 43.6 | 45.2 | 51.0 |
| tsunagite-d2 | 3 | 0.153 | 14.8 | 45.6 | 63.1 |
| tsunagite-d3 | 5 | 0.163 | 19.5 | 45.4 | 59.2 |
| tsunagite-d4 | 153 | 0.365 | 30.4 | 45.2 | 51.4 |
| tsunagite-d5 | 368 | 0.367 | 40.8 | 45.2 | 51.9 |
| tsunagite-d6 | 524 | 0.395 | 47.3 | 45.0 | 50.6 |
| umiyuri-d2 | 0 | — | 11.2 | 46.1 | 65.2 |
| umiyuri-d3 | 7 | 0.143 | 20.4 | 45.5 | 64.8 |
| umiyuri-d4 | 36 | 0.355 | 22.3 | 45.3 | 54.2 |
| umiyuri-d5 | 152 | 0.312 | 30.7 | 45.1 | 51.0 |

按动作文件的离面曲线单独复核 8,623 个接触，掌心到机台平面的最大距离为 0.000051 px。击打按实际命中时刻取值，保持和滑轨检查首尾及区间内所有离面关键点。

## 连续性与判定点稳定性

每帧检查参数全幅变化与掌心位移。投影误差比较 Core 掌心顶点和送往 WebGL 的顶点。附加动作影响取同一帧关闭表情和腕部姿态等通道后，掌心坐标变化的最大绝对值。腰部和下蹲保留配套的手臂补偿。

| 动作 | 时长 (s) | 采样时刻数 | 最大参数帧差 | 最大掌心帧差 (px) | 投影误差 (px) | 附加动作影响 (px) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 7-wonders-d2 | 153.214375 | 20,245 | 18.32% | 57.59 | 0.000027 | 0.0000 |
| 7-wonders-d3 | 153.214375 | 24,081 | 18.32% | 55.65 | 0.000027 | 0.0000 |
| 7-wonders-d4 | 153.214375 | 33,993 | 18.48% | 163.42 | 0.000027 | 0.0000 |
| 7-wonders-d5 | 153.214375 | 39,843 | 36.76% | 240.56 | 0.000027 | 0.0000 |
| tsunagite-d2 | 171.463208 | 22,941 | 18.32% | 155.94 | 0.000027 | 0.0000 |
| tsunagite-d3 | 171.463208 | 24,190 | 18.32% | 58.46 | 0.000027 | 0.0000 |
| tsunagite-d4 | 171.463208 | 46,071 | 29.72% | 258.61 | 0.000027 | 0.0000 |
| tsunagite-d5 | 171.463208 | 44,153 | 22.56% | 189.23 | 0.000027 | 0.0000 |
| tsunagite-d6 | 171.463208 | 51,480 | 37.07% | 219.98 | 0.000027 | 0.0000 |
| umiyuri-d2 | 137.321125 | 15,208 | 18.32% | 41.33 | 0.000025 | 0.0000 |
| umiyuri-d3 | 137.321125 | 17,755 | 18.32% | 43.56 | 0.000027 | 0.0000 |
| umiyuri-d4 | 137.321125 | 20,595 | 18.32% | 73.58 | 0.000027 | 0.0000 |
| umiyuri-d5 | 137.321125 | 38,991 | 18.32% | 124.11 | 0.000027 | 0.0000 |

## 星星启动

共 511 组滑轨，其中 13 组用 `##` 指明等待秒数。WiFi 的三条线共用一个启动时刻，双掌各负责一侧。按实际用手检查 521 条轨迹，提前起划 0 条。错位延迟从谱面启动时刻算起。

同手击打星头后，空闲不超过 1.2 秒并继续划这条轨道的情况共 225 次。回放时按 60 Hz 取 5,689 个掌心位置，距原键中心最多 0.620 px。另有击打、另一条轨迹占手或换手时，允许手离开原键。

浏览器分别绘制独立谱面和叠加画面，逐条检查 531 条可见轨迹（含 WiFi 中线）。共抽查 7,662 次，其中 3,186 次在启动前。另有 1,062 次回退到星头前 1 ms，检查击打图标与沿轨星星的切换。等待中星星最大转角为 0.000000 rad。与独立插值相比，星星绘制中心最大偏差为 0.000026 px，剩余轨迹起点最大偏差为 0.000008 px。这里比较 Canvas 绘制坐标，掌心误差单独统计。

逐谱绘制记录　[7-wonders-d2](evidence/7-wonders-d2/launches.json) · [7-wonders-d3](evidence/7-wonders-d3/launches.json) · [7-wonders-d4](evidence/7-wonders-d4/launches.json) · [7-wonders-d5](evidence/7-wonders-d5/launches.json) · [tsunagite-d2](evidence/tsunagite-d2/launches.json) · [tsunagite-d3](evidence/tsunagite-d3/launches.json) · [tsunagite-d4](evidence/tsunagite-d4/launches.json) · [tsunagite-d5](evidence/tsunagite-d5/launches.json) · [tsunagite-d6](evidence/tsunagite-d6/launches.json) · [umiyuri-d2](evidence/umiyuri-d2/launches.json) · [umiyuri-d3](evidence/umiyuri-d3/launches.json) · [umiyuri-d4](evidence/umiyuri-d4/launches.json) · [umiyuri-d5](evidence/umiyuri-d5/launches.json)

[逐条起划记录（CSV）](SLIDES-15nene_unit.csv)含 521 条计分轨迹。等待从谱面星头时刻算起，错位延迟从星星启动时刻算起。R、L 分别表示角色右手和左手，起止时刻以音频起点为零。

### 谱面指定的等待秒数

启动 `pnpm preview` 后，点击曲目可定位星头。

| 曲目 | 谱面记号 | 星头 (s) | 等待 (ms) | 星星启动 (s) | 手起划 (s) | 终点 (s) | 击打 → 起划 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| [tsunagite-d3](http://127.0.0.1:4173/?song=tsunagite-d3&inspect=launch&t=87.60928817778682) | `1q4[0.3378##1.6892]` | 87.6093 | 337.8 | 87.9471 | 87.9471 | 89.6363 | R → R |
| [tsunagite-d3](http://127.0.0.1:4173/?song=tsunagite-d3&inspect=launch&t=90.31199088048953) | `5-8[0.3378##1.0135]` | 90.3120 | 337.8 | 90.6498 | 90.6498 | 91.6633 | R → R |
| [tsunagite-d4](http://127.0.0.1:4173/?song=tsunagite-d4&inspect=launch&t=2.7027027027027026) | `4x>5[0.6757##7.014]` | 2.7027 | 675.7 | 3.3784 | 3.3784 | 10.3924 | L → L |
| [tsunagite-d4](http://127.0.0.1:4173/?song=tsunagite-d4&inspect=launch&t=2.7238175675675675) | `5x<4[0.6784##6.9902]` | 2.7238 | 678.4 | 3.4022 | 3.4022 | 10.3924 | R → R |
| [tsunagite-d4](http://127.0.0.1:4173/?song=tsunagite-d4&inspect=launch&t=156.19036925886672) | `2<1<8<7<6>5>4>3>2[0.3378##3.5637]` | 156.1904 | 337.8 | 156.5282 | 156.5682 | 160.0919 | L → L |
| [tsunagite-d5](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=launch&t=2.7027027027027026) | `6<6[0.6757##4.2255]` | 2.7027 | 675.7 | 3.3784 | 3.3784 | 7.6039 | R → R |
| [tsunagite-d5](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=launch&t=10.39237206749897) | `8<5[0.8721##0.1689]` | 10.3924 | 872.1 | 11.2645 | 11.2645 | 11.4334 | R → R |
| [tsunagite-d5](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=launch&t=42.34554617183586) | `5<1[0.6757##0.7614]` | 42.3455 | 675.7 | 43.0212 | 43.0212 | 43.7826 | L → R |
| [tsunagite-d5](http://127.0.0.1:4173/?song=tsunagite-d5&inspect=launch&t=43.02122184751154) | `1s5[0.7614##1.3792]` | 43.0212 | 761.4 | 43.7826 | 43.7826 | 45.1618 | L → L |
| [tsunagite-d6](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=launch&t=2.7027027027027026) | `8<8[0.6757##4.2255]` | 2.7027 | 675.7 | 3.3784 | 3.3784 | 7.6039 | R → R |
| [tsunagite-d6](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=launch&t=10.39237206749897) | `8<5[0.8721##0.1689]` | 10.3924 | 872.1 | 11.2645 | 11.2645 | 11.4334 | R → R |
| [tsunagite-d6](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=launch&t=44.3813770830212) | `1>4[1.1671##0.1689]` | 44.3814 | 1167.1 | 45.5485 | 45.5485 | 45.7174 | L → L |
| [tsunagite-d6](http://127.0.0.1:4173/?song=tsunagite-d6&inspect=launch&t=102.13631520481506) | `8-4[1.3514##0.1689]b` | 102.1363 | 1351.4 | 103.4877 | 103.4877 | 103.6566 | R → R |

## 待机与避让

按单手统计，超过 1.2 秒的空档共 430 段。其中 425 段停在 6–7 或 2–3 键之间，5 段选用相邻的框中点。从实测击打和滑轨时钟恢复空档，去掉回框、出手各 0.48 秒的行程后按 60 Hz 取样。

落掌 45,662 帧，偏离停靠点最多 0.667 px。另有 425 帧抬手避让。计入避让帧，待机掌心到最近按键或触摸中心的最小距离为 45.86 px，两掌最小间距为 131.65 px。

## 肩袖连接

逐帧检查 121,172 帧。在关节周围 240 × 240 px 范围内，以半分辨率分别绘制肩盖与袖面。两层不透明度同时达到 128/255 的像素记为重叠，重叠数为零时记为分离。左右以观众看到的画面为准。该检查仅评估两块衣料的连接。

| 动作 | 帧数 | 分离帧数 左 / 右 | 最少重叠像素 左 / 右 | 报告 |
| --- | ---: | ---: | ---: | --- |
| 7-wonders-d2 | 9,193 | 0 / 0 | 276 / 275 | [通过](evidence/7-wonders-d2/shoulders.json) |
| 7-wonders-d3 | 9,193 | 0 / 0 | 227 / 263 | [通过](evidence/7-wonders-d3/shoulders.json) |
| 7-wonders-d4 | 9,193 | 0 / 0 | 102 / 182 | [通过](evidence/7-wonders-d4/shoulders.json) |
| 7-wonders-d5 | 9,193 | 0 / 0 | 130 / 139 | [通过](evidence/7-wonders-d5/shoulders.json) |
| tsunagite-d2 | 10,288 | 0 / 0 | 262 / 267 | [通过](evidence/tsunagite-d2/shoulders.json) |
| tsunagite-d3 | 10,288 | 0 / 0 | 236 / 255 | [通过](evidence/tsunagite-d3/shoulders.json) |
| tsunagite-d4 | 10,288 | 0 / 0 | 141 / 143 | [通过](evidence/tsunagite-d4/shoulders.json) |
| tsunagite-d5 | 10,288 | 0 / 0 | 135 / 150 | [通过](evidence/tsunagite-d5/shoulders.json) |
| tsunagite-d6 | 10,288 | 0 / 0 | 153 / 137 | [通过](evidence/tsunagite-d6/shoulders.json) |
| umiyuri-d2 | 8,240 | 0 / 0 | 271 / 278 | [通过](evidence/umiyuri-d2/shoulders.json) |
| umiyuri-d3 | 8,240 | 0 / 0 | 246 / 261 | [通过](evidence/umiyuri-d3/shoulders.json) |
| umiyuri-d4 | 8,240 | 0 / 0 | 226 / 180 | [通过](evidence/umiyuri-d4/shoulders.json) |
| umiyuri-d5 | 8,240 | 0 / 0 | 133 / 128 | [通过](evidence/umiyuri-d5/shoulders.json) |

## 画面抽查

[17 连内外键](evidence/tsunagite-d6/jacks.jpg) · [触摸接双星](evidence/tsunagite-d6/touch-feed.jpg) · [7 键到 4 键连续六帧](evidence/tsunagite-d6/crossing.jpg) · [双弧交点](evidence/tsunagite-d6/handoff.jpg) · [4、5 键肩肘姿势](evidence/umiyuri-d5/low-keys.jpg) · [一拍启动](evidence/7-wonders-d5/launch.jpg) · [WiFi 错位标时](evidence/7-wonders-d5/launch-guide.jpg) · [显式等待](evidence/tsunagite-d6/launch.jpg) · [独立谱面等待](evidence/tsunagite-d6/launch-guide.jpg) · [肘、腕与掌心](evidence/tsunagite-d6/wrist.jpg) · [重心与掌心](evidence/tsunagite-d6/posture.jpg) · [回框与避让](evidence/tsunagite-d6/rest.jpg) · [快速交互](evidence/7-wonders-d5/trill.jpg) · [WiFi 双手展开](evidence/7-wonders-d5/fan.jpg) · [星星错位](evidence/tsunagite-d6/late-slide.jpg) · [七点扫键](evidence/7-wonders-d5/contacts.jpg) · [五点扫键](evidence/tsunagite-d6/contacts.jpg)

与上一轮回放对照，13 份动作中有 1 份更新。8,623 个接触的用手、击打时刻和滑轨起止时间均一致。共对齐 226,853 个击打、保持和滑轨采样点，掌心位置最大差值为 0.000 px。[判定点对照](evidence/contacts-comparison.json)

在相同的同手等待区间内，掌心距原键中心的最大偏差由 0.620 px 变为 0.620 px。

关闭身体动作和表情后独立重算，3,447 个接触的手序及时间一致，击打和持续段首尾的掌心位置最大差值为 0.525 px。[身体联动对照](evidence/posture-comparison.json)

## 整曲导出

本地视频为 1920×1080、60 FPS 的 H.264 和 AAC。逐片完整解码，逐帧核对时间戳，另外检查开头、中段、末段各一个音频窗口。视频文件不入库，详见[导出命令](../README.md)。

| 本地视频 | 帧数 | 大小 (MiB) | 时间戳最大误差 (ms) | 音频偏移 (ms) | 最小相关系数 | 报告 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [7-wonders-d5](videos/7-wonders-d5.mp4) | 9,193 | 257.0 | 0.000333 | 0.000 / 0.000 / 0.000 | 0.99886 | [通过](evidence/7-wonders-d5/video.json) |
| [tsunagite-d6](videos/tsunagite-d6.mp4) | 10,288 | 288.1 | 0.000333 | 0.000 / 0.000 / 0.000 | 0.99897 | [通过](evidence/tsunagite-d6/video.json) |
| [umiyuri-d5](videos/umiyuri-d5.mp4) | 8,240 | 238.9 | 0.000333 | 0.000 / 0.000 / 0.000 | 0.99816 | [通过](evidence/umiyuri-d5/video.json) |

### 成片画面对照

直接从 MP4 取出首尾、每个拼接点前后和快速动作的画面，与同一时刻重新绘制的 WebGL 画面对照。下表给出各次抽查中最大的 RGB 平均绝对误差，按 0 至 255 计算。肘部左右分开测量，取较大值。若相邻帧掌心移动至少 36 px，要求当前帧的手部误差低于相邻帧。

| 动作 | 抽查帧数 | 快移相邻帧对照次数 | 前景误差 | 掌心周围误差 | 肘部周围误差 | 报告 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 7-wonders-d5 | 38 | 24 | 3.13 | 4.79 | 4.02 | [通过](evidence/7-wonders-d5/pictures.json) |
| tsunagite-d6 | 127 | 113 | 3.33 | 5.14 | 3.42 | [通过](evidence/tsunagite-d6/pictures.json) |
| umiyuri-d5 | 25 | 11 | 2.98 | 4.10 | 2.90 | [通过](evidence/umiyuri-d5/pictures.json) |
