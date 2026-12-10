# DC-S9 · 可直接在菜单解锁的拍照能力清单（Track F / 菜单原生）

来源：MC8259_allmenu.xml（menuset model=S9 version=2.0 date=20260624，共 934 个 menu item，单一 menuset，逐项无 enable/visible/condition 门控属性）。

判定口径：cmd_mode=setsetting + cmd_type 落在拍照设置族 → 这些就是相机菜单本身可设、无需任何补丁/注入的内容。

## 一、菜单原生可解锁（直接可设）

| 能力 | cmd_type | 可直接设置的值 |
|---|---|---|
| 驱动模式(单张/连拍/HRS/间隔/定时) | drivemode | normal, burst, stopmotion_interval, selftimer, hrs |
| HRS 手持合成 开/关 | hrs_handheld | on, off |
| HRS 画质(auto/fine/raw/raw_fine=合成RAW) | hrs_quality | auto, fine, raw_fine, raw |
| HRS 像素尺寸(xl/ll) | hrs_pictsize | xl, ll |
| HRS 同步记录 | hrs_simul_rec | __value__ |
| HRS 等待时间(1/8..30s) | hrs_wait_time | 30, 15, 8, 4, 2, 1, 1/2, 1/4, 1/8, off |
| HRS IS 模式(mode1/2) | hrs_is_mode | mode1, mode2 |
| 包围(曝光/焦点/WB/画幅) | bracket | off, exposure, focal, focus, wb, wb_k, aspect |
| 包围曝光步长(3/5/7张 x 1/3,2/3,1EV) | bracket_exposure_step | 3shot_1/3ev, 3shot_2/3ev, 3shot_1ev, 5shot_1/3ev, 5shot_2/3ev, 5shot_1ev, 7shot_1/3ev, 7shot_2/3ev, 7shot_1ev |
| 包围曝光顺序(center/asc) | bracket_exposure_sequence | center, asc |
| 包围连拍方式(single/burst) | bracket_exposure_shoot_type | single, burst |
| 变焦包围张数(3/5/all) | bracket_focal_shoot_num | 3, 5, all |
| 焦点包围步长(1..10) | bracket_focus_step | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| 焦点包围张数 | bracket_focus_shoot_num | __value__ |
| 焦点包围顺序 | bracket_focus_sequence | center, asc |
| PhotoStyle(含 HLG/VLog/LUT/custom) | photostyle | standard, vivid, natural, l_cla_neo, flat, scenery, portrait, bw, l_bw, l_bw_d, l_bw_s, leica_bw, cinelike_d2, cinelike_v2 … |

## 二、非菜单项（S9 菜单 XML 内无 item、drivemode 也无此值）

| 能力 | 状态 | 实际可达通道 |
|---|---|---|
| HDR Still | 固件已实现，菜单无入口 | 服务模式 debug shell rec_test 8（真机已出 JPEG）或 psm 注入 |
| 多重曝光 multi_expo | 固件已实现，菜单无入口 | rec_test 3（真机已验证进入包围） |
| 4K / 6K Photo | psm 识别 NET_DATA_SETTING_TYPE_4K_PHOTO/_6K4K_PHOTO，菜单无入口 | psm /flow/xml/control 注入 |
| Live Composite | psm 有 live_composite + 06 lighten blend，菜单无入口 | psm 注入 + 06 混合引擎 |
| HLG Photo 计算模式 | 菜单只有 HLG 静态 PhotoStyle(ph_sty_hlg) | psm NET_DATA_SETTING_TYPE_HLG_PHOTO |

## 三、结论与优先级

- 「优先菜单解锁」的现实集合 = 上表一：HRS（含合成 RAW）、包围曝光/焦点/WB/画幅包围、PhotoStyle（HLG/VLog/LUT/custom）、定时/间隔。全部菜单直设、零补丁、断电复原。

- 计算模式族（HDR/多曝/4K-6K Photo/Live Composite）不是 S9 菜单项，无法『直接在菜单』出现；HDR/多曝走 debug shell，4K/LiveComposite/HLG 计算需 psm 注入（要求 psm 网络可达）。

- 若要它们成为真正的『菜单条目』，须向 psm 推送自定义 allmenu XML（PsmCmd_JsonXmlStart），追加对应 cmd_type 的 item —— 依赖相机 USB 网络(NCM/Gateway NC Adapter)起来。
