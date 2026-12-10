# Track F · 精选 BUG 复核 + 真机测试 SOP/演练

配套 docs/19 注入包。本文件把真机踩到的坑固化成复核项，并给出高效、可回退的真机测试流程。

## 0. 精选 BUG 复核(10 项)
| # | 现象 | 证据 | 复核方法 | 规避 | 级别 |
|---|---|---|---|---|---|
| B1 | capture 后串口断、相机重启 | COM3 由 \Device\USBSER000 重枚举为 USBSER001，WriteFile OSError | 记录 \Device\USBSERxxx 前后变化 | 走 NCM 网络注入(/cam.cgi over 192.168.54.x)，不用服务模式 CDC 触发 capture；若必须 CDC，捕获前后重连 | 高 |
| B2 | 拍了没文件 | sfwinfo ProcCount/Jpeg/Raw=0、AllocatedStorageMediaCount=0 | /flow/record/info + /flow/sdCard/status | 插 SD 卡+正常拍摄档；服务模式只做只读 | 高 |
| B3 | rec_test 日志错乱/首字符被吃/滞后一条 | rec_test 2 回显 'ec_test'，DTQ 积压 | 连续两次 rec_test 之间看是否有残留回包 | 弃用 rec_test 拍摄；若用，发前 2 空行同步、等 '>' 提示、一次一条 | 中 |
| B4 | 改菜单后提示‘请关闭相机重新打开’ | DC-S9 启动前 menu slot<->res_id 自洽校验 | 改前备份原值，改后看是否进入重启提示 | 只用 psm 设置层，不写菜单 slot，不跨 res_id | 高 |
| B5 | psm 端口显示 OPEN 却连不上 | 192.168.54.x OPEN 实为 FlClash TUN(Meta Tunnel 28.0.0.1) 假连通，raw HTTP 超时 | 查网卡(Gateway NC Adapter)、tracert、对比真实 NCM 网关 | 关闭 TUN/代理或加直连路由；先 capability 通再继续 | 高 |
| B6 | 误写坏机风险 | EEPROM 禁区 0x10F810000..0x10F9163FF 绝不写 | 任何写前核对地址区间 | psm 路线零 flash 写，天然免疫；禁 eq 写该段 | 高 |
| B7 | 触 Live View 钩子掉线 | 0x11CC5FA70 热写断连 | - | 本方案不碰 LV hook | 中 |
| B8 | 追 RAW 视频走空 | 机内无 RAW/ProRes RAW 视频编码器 | - | RAW_BIT 只做静态 14bit；不做 RAW 视频 | 低 |
| B9 | 相机频繁重启 | 多与 CDC 触发 capture 相关 | 统计重启与操作时序 | 走 NCM + 单步 + 每步健康检查 | 中 |
| B10 | set 了但没生效 | 相机可能静默归一化/拒绝非法值 | set 后立即 getsetting 回读比对 | 值必须来自 capability；回读不符即失败，不连发 | 中 |

## 1. 真机前置门(全绿才开测)
- G1 相机切 USB-NCM/网络图传模式，电脑出现 192.168.54.x/24 网卡。
- G2 关闭 FlClash/代理或排除该网段；ping 相机真实网关可达(非 TUN 假连通)。
- G3 SD 卡在位可写：/flow/sdCard/status 返回 media=1。
- G4 供电充足(假电池/满电)，避免中途掉电。
- G5 capability 读取成功且含目标 NET_DATA_SETTING_TYPE_*。
- G6 已 baseline getsetting 记录目标项原值(回滚用)。

## 2. 测试 SOP(一次只动一个能力)
1. 连通：python tools/mlphoto_inject.py capability --host HOST  确认拿到能力表。
2. 记录基线：python tools/mlphoto_inject.py get NET_DATA_SETTING_TYPE_XXX  (逐项) -> 存 tmp/baseline.json。
3. 预演：python tools/mlphoto_inject.py probe <feat> --dry-run  只看请求，不发。
4. 真跑：python tools/mlphoto_inject.py recipe <feat> --host HOST
5. 校验：脚本自动回读 + record_info 计数；再人工看 SD 卡/回放是否出现合成/4K 图。
6. 记录：tmp/inject_last.json；PASS 再进下一个能力。
7. 失败即停：回读不符或计数不增，视为失败，先复原再排查，不连发。

## 3. 每能力测试卡(pass 判据)
- 判据统一 = 回读==目标 且 /flow/record/info 计数增 且 (4K/6K)GetinfoMultiphoto 出现抓帧 且 SD 卡出现对应文件。
- 建议顺序(由稳到险)：hrs_composite(菜单已原生,最稳冒烟) -> photo_format_raw -> hlg_photo -> fourk_photo -> sixk_photo -> bracket_hdr -> bracket_expo_multiexpo -> live_composite(schema 待抓包)。

## 4. 回滚(零固件写，天然可逆)
- 单能力：把该能力设置 setsetting 回基线值即可。
- 全清：断电/扣电池 5 秒，所有 RAM 状态消失，恢复出厂行为。
- 本方案不写 Flash，故不存在‘刷坏’风险。

## 5. 演练结论(离线)
- mock psm selftest：8/8 配方 PASS，capture 计数 7，证明命令组装、回读对比、校验链路全部跑通。
- 真机首跑只需换 --host；先跑 hrs_composite 冒烟，再逐个放开。
## 6. 复核补充(第二轮)

- B11 getsetting 未证实：psm 无 cam.cgi?mode=getsetting 字面量。**复核后行为**：setsetting 后回读改判 CONFIRMED / UNVERIFIED / FAIL 三级；UNVERIFIED(读不到值)不判失败，改走 capability 解析值域；真机首日以 capability 为唯一事实源。

- B12 live_composite 触发未证实：live_composite_ready/start 为状态键非 camcmd 值；在抓包证实前该配方只做设置+回读，不触发。

- 复核后演练：8/8 PASS，live_composite 触发跳过。