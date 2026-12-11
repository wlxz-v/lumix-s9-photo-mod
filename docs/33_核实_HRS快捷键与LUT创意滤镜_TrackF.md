# 33 · 核实：HRS 是否在快捷按键、创意滤镜是否走 LUT 按钮（TrackF）

> 主人两条记忆的核实结论：**都对**，而且比“隐藏解锁”更好——这两项在 S9 FW0210 里是**原生功能**，不是要靠补丁挖出来的。

## 0. 结论表

| 说法 | 结论 | 硬证据 |
|---|---|---|
| 手持高分辨率（HRS）在快捷按键里切换 | **成立** | S9 菜单(menuset model="S9")含 Drive Mode 项 menu_item_id_drivemode_hrs『High Resolution Shot』+ HRS 设置子菜单(hrs_handheld on/off, hrs_quality)；psm 有全套 HRS_* 设置类型；psm 有 FnButtonSetting + fn_button/getlist → 可把 Drive Mode 挂到 Fn 键，按 Fn 切到 HRS |
| 创意滤镜在 LUT 按钮切换 | **成立** | PhotoStyle 里就是 rt_lut（Real-Time LUT）+ custom_lut1..10（自定义 LUT 槽）；psm 有整套 LUT 子系统（/lut/info,file,send,rename,delete,rearrange,set-display-setting；LUT_SETTING/PREVIEW/USAGE/DISPLAY/PROFILE；lut_vlog / lut_arrilog / realtimelut） |

## 1. HRS —— 原生 Drive Mode，可挂 Fn

菜单 XML（根A_rootfs1/etc/menuxml/MC8259_allmenu.xml，头 <menuset model="S9" version="2.0" date="20260624">，934 item）：
- <item id="menu_item_id_drivemode_hrs" title_id="title_drivemode_hrs" cmd_mode="setsetting" cmd_type="drivemode" cmd_value="hrs"> —— Drive Mode 组里的『High Resolution Shot』，无门控属性。
- <item id="menu_item_id_hrs" title_id="title_hrs_settings"> 子菜单：hrs_handheld(Handheld High-Res) on/off、hrs_quality(图像质量)。

psm（根B_rootfs2/usr/pvc/bin/psm）HRS 设置类型（NET_DATA_SETTING_TYPE_HRS_*）：HRS_PICTSIZE / HRS_QUALITY / HRS_SIMUL_REC / HRS_WAIT_TIME / HRS_IS_MODE / HRS_HANDHELD；settable 名表里也有 hrs_pictsize/hrs_quality/hrs_simul_rec/hrs_wait_time/hrs_synthesis/hrs_is_mode。

Fn 键：psm 有 PsmCmd_Setsetting_FnButtonSetting、NET_DATA_SETTING_TYPE_FN_BUTTON_SETTING、端点 token fn_button + getlist。含义：Fn 键可赋值，Drive Mode（含 HRS）是可赋值项；把 Drive Mode 挂到 Fn 后，按 Fn 循环档位即可进 HRS —— 与主人记忆一致。

## 2. 创意滤镜 —— PhotoStyle 的 Real-Time LUT，走 LUT 按钮

菜单 XML PhotoStyle 项含：menu_item_id_ph_sty_rt_lut（cmd_type=photostyle, cmd_value=rt_lut）与 custom_lut1..10（对应 custom1..10，图 lvf_image_ctrl_lut_1..10）。即创意滤镜/LUT 就在 PhotoStyle 里。

psm LUT 子系统（全部实串）：
- 命令：PsmCmd_Lutctrl_GetList / Add / Delete / Reply。
- 端点：/lut/info、/lut/file、/lut/send-prepare、/lut/send、/lut/abort-send、/lut/rename、/lut/delete、/lut/rearrange、/lut/set-display-setting。
- 设置类型：LUT_PREVIEW / LUT_USAGE / LUT_SETTING / LUT_DISPLAY / LUT_PROFILE。
- 基色/槽：lut_vlog（V-Log）、lut_arrilog（ARRI LogC3）、realtimelut、lut1..lut5。
这说明机身 LUT 按钮背后是一整套实时 LUT 管线，切换创意 LUT/加载 LUT 都归它 —— 与主人记忆一致。

## 3. 对 docs/32 的修正

docs/32 把 HRS 与“PhotoStyle 滤镜”列为待解锁候选，**修正为原生**：
- HRS：S9 菜单原生 Drive Mode。**不是隐藏项**，用户菜单选 Drive Mode→High Resolution Shot，或把 Drive Mode 挂到 Fn 键即可。之前“隐藏”的判断作废。
- 创意滤镜：PhotoStyle 原生 rt_lut + 自定义 LUT，LUT 按钮直接切。**不是隐藏项**。
- 真正仍属隐藏/需补丁的：14-bit RAW（ccd_mon_out.sRawBitInfo 位深）、传感器读出模式/HFR（sDriveInfo）、HDR/multi_expo/LiveComposite（rec_test 空壳，cfg 锚点未挖到）。

## 4. 真机一步确认（相机连上后）
1. 菜单 → 拍摄 → Drive Mode：应能看到『高分辨率拍摄』；进 HRS 设置看『手持高分辨率』开关。
2. Fn 键设置：用 getlist（/cam.cgi?mode=getlist 或控制台）拉可赋值项，确认含 drive mode / HRS。
3. PhotoStyle：列里应有『实时 LUT』+ 自定义 LUT1..10；按机身 LUT 按钮直达。

## 5. 附：命令行取证脚本
tools/mlphoto_caps_map.py（events|structs）与本次 tmp/_scan_*.py 均可复现；关键词：hrs_handheld、drivemode_hrs、ph_sty_rt_lut、FnButtonSetting、fn_button/getlist、/lut/*。
