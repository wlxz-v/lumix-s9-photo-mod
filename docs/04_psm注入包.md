# Track F · psm 注入包 (Injection Pack)

零固件写、RAM-only 等价的设置层注入方案：全部走 psm 的 HTTP 接口，不改 Flash/eMMC/EEPROM，断电即复原。

## 0. 安全边界
- 只调用 psm HTTP 接口(/cam.cgi 与 /flow/*)，不写任何固件分区，不碰菜单 slot，不写 EEPROM 禁区 0x10F810000..0x10F9163FF。
- 菜单 XML 推送通道(/flow/xml/*)仅作备选记录，默认不启用(涉及 res_id 自洽校验风险)。
- 目标值以相机 capability 表在线发现为准，配方里的值只是候选。

## 1. 协议面(两个平面)
- 经典 CGI：GET http://HOST/cam.cgi?mode=<mode>&type=<TYPE>&value=<V>[&value2=<V2>]
- JSON/XML flow：/flow/xml/{start,control,send}、/flow/status/setValue、/flow/record/info、/flow/sdCard/status；/remote/{set-setting,get-setting,camcmd,get-state}
- 相机内也有 XML camcmd 标签形式：手写标签 capture / pictmode / recmode

## 2. 端点表(psm 实串)
| 端点 | 用途 |
|---|---|
| /cam.cgi?mode=getinfo&type=capability | 读能力表(设置项+值域) |
| /cam.cgi?mode=getsetting&type=TYPE | 读某设置当前值 |
| /cam.cgi?mode=setsetting&type=TYPE&value=V | 置某设置 |
| /cam.cgi?mode=camcmd&value=CAPTURE | 触发动作 |
| /cam.cgi?mode=getstate | 机身状态 |
| /flow/record/info | 录像/拍摄计数校验 |
| /flow/sdCard/status | SD 卡在位/可写 |
| /flow/xml/{start,control,send} | 菜单 XML 分块推送(备选) |

## 3. 拍照设置类型(net setting, psm 实串)
- 4K/6K Photo：4K_PHOTO、4K_PHOTO_ASPECT、4K_PHOTO_LOOP_REC、4KCROP、6K4K_PHOTO、PHOTO_SIZE_BURST_SPEED
- 静态格式：PHOTO_FORMAT、RAW_BIT、QUALITY、ASPECT_RATIO、PICTSIZE*、PICTSIZETYPE
- 高动态/合成：HLG_PHOTO、PHOTOSTYLE、PHOTOSTYLE2、BRACKET_HDR
- 包围/多重曝光：DRIVE_MODE、DRIVEMODE_FLAT、AUTO_BRACKET、BRACKET_TYPE、BRACKET_HDR、BRACKET_EXPOSURE、BRACKET_EXPOSURE_STEP、BRACKET_EXPOSURE_SEQ、BRACKET_EXPOSURE_SHOOT_TYPE、BRACKET_FRAMES、BRACKET_FOCUS_*、BRACKET_FOCAL_SHOOT_NUM
- 高分辨率位移：HRS_PICTSIZE、HRS_QUALITY；间隔：INTERVAL_SHOOT_NUM/INTERVAL；自拍：SELFTIMER、SELFTIMER_CUSTOMSET

## 4. camcmd 触发词汇(psm 实串)
capture / capture_cancel / halfshutter / halfshuttercancel / pictmode / recmode / playmode / recstart / recstop / video_recstart / video_recstop / intermittentstart / intermittentstop / pushaf / wbset / balchkstart / balchkstop / zoomstop / tele-normal / wide-normal / poweroff
静态拍照触发 = camcmd capture；进入照片档 = camcmd pictmode。

## 5. 注入配方(8 条)
| 配方 | 设置序列 | 触发 | 校验 |
|---|---|---|---|
| fourk_photo | 4K_PHOTO=on + 4K_PHOTO_ASPECT=16:9 | capture | 回读 4K_PHOTO, 4K_PHOTO_ASPECT |
| sixk_photo | 6K4K_PHOTO=on + 4K_PHOTO_ASPECT=4:3 | capture | 回读 6K4K_PHOTO |
| hlg_photo | HLG_PHOTO=on + PHOTO_FORMAT=jpeg | capture | 回读 HLG_PHOTO |
| live_composite | DRIVE_MODE=bracket | 无(候选 live_composite_start, 通道未证实) | 回读 DRIVE_MODE |
| photo_format_raw | PHOTO_FORMAT=raw+jpeg + RAW_BIT=14bit | capture | 回读 PHOTO_FORMAT, RAW_BIT |
| bracket_hdr | DRIVE_MODE=bracket + BRACKET_HDR=on + BRACKET_TYPE=hdr | capture | 回读 BRACKET_HDR, DRIVE_MODE |
| bracket_expo_multiexpo | DRIVE_MODE=auto_bracket + BRACKET_EXPOSURE=on + BRACKET_EXPOSURE_STEP=1EV + BRACKET_EXPOSURE_SHOOT_TYPE=single | capture | 回读 BRACKET_EXPOSURE, DRIVE_MODE |
| hrs_composite | DRIVE_MODE=hrs + HRS_QUALITY=raw_fine | capture | 回读 HRS_QUALITY, DRIVE_MODE |

说明：
- HDR Still 与多重曝光此前被判为‘仅固件补丁’，但 psm 具备 BRACKET_HDR/BRACKET_EXPOSURE/DRIVE_MODE 生产设置，很可能可直接经 psm 打开，故升级为可注入配方(bracket_hdr / bracket_expo_multiexpo)，真机以 capability 值域确认为准。
- Live Composite 的 psm 仅见 live_composite_ready/start 两键，触发语义待抓包；其合成内核=P06 lighten blend(0x11E3D3760)。

## 6. 值发现与校验流程(真机必走)
1. capability = GET mode=getinfo&type=capability -> 得到每个 TYPE 合法值域。
2. baseline = 对目标 TYPE 逐个 getsetting，记录原值(回滚用)。
3. 逐个 setsetting；每次 set 后立即 getsetting 回读，回读!=目标即失败(相机可能静默归一化/拒绝)。
4. camcmd capture 触发；等 2s。
5. 校验 = /flow/record/info 计数 +(4K/6K)GetinfoMultiphoto/4KphotoMarking + /flow/sdCard/status。

## 7. 工具与离线演练
- tools/mlphoto_inject.py：features / selftest / recipe / probe / capability / get / set / camcmd。
- 内置 mock psm(内存态)，selftest 离线演练全部 8 条配方：8/8 PASS，capture 计数 7。日志 tmp/inject_selftest.json。
- 真机只改 --host/--port；先 probe --dry-run 看请求，再真跑。

## 8. 菜单 XML 推送(备选，默认关闭)
- 通道：/flow/xml/start -> /flow/xml/control -> /flow/xml/send，分块键 xml_key/xmlDataSize/xmlSingleSize。
- 用于推送修改后的 allmenu(XML)；因 DC-S9 严格 res_id 自洽校验，跨 res_id 强改会触发‘请关闭相机重新打开’，仅在设置层不足时评估。
## 9. 复核记录(R1-R3)
- R1 协议面：psm 中存在的 cam.cgi?mode= 字面量仅 camcmd/getinfo/getstate/setsetting/startstream/stopstream/wirelesstwin。**getsetting 不是已证实 CGI 模式**（仅有裸 token，位于 mode 分发警告旁）→ 工具已把 getsetting 降级为未证实通道，读回失败自动回退 capability 解析。
- R2 live_composite：live_composite_ready/start 与 interval_ng_mode/interval_canceled/image_stabilizer_on 同簇，是**状态键**而非 <camcmd> 值（<camcmd>live_composite_start</camcmd> 整串不存在）→ 配方触发改为 None+候选，等抓包证实。
- R3 依赖复核：8 条配方依赖的全部 18 个 NET_DATA_SETTING_TYPE_* 在 psm 均命中(x1-x4)，无缺失。docs/18 九个符号字节级复核全 TRUE，P05 4K_PHOTO@0x19C284F / 4KphotoMarking@0x19BCC51 命中。
- 复核后 selftest 复跑：8/8 PASS（live_composite 触发跳过、标注候选）。