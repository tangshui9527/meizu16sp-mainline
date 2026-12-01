# meizu16sp-mainline: Meizu 16s Pro (`m1973`) Mainline Linux & Debian 13 ARM64

将 **魅族 16s Pro（Meizu 16s Pro / `m1973` / 高通骁龙 855 Plus SM8150-AC）** 改造为运行 **上游主线 Linux 内核（`v7.3.7`）+ Debian 13 (Trixie) ARM64** 的低功耗随身无头服务器 / AI 视觉节点的完整工程。

---

## 核心特性与设计原则

1. **纯无头（Headless）稳定启动 + 救援通道**
   - 早期内核与用户态均提供 USB Gadget 虚拟串口 `/dev/ttyGS0`（严格禁用 `CONFIG_U_SERIAL_CONSOLE` 防死锁，使用 `CONFIG_USB_G_SERIAL=y` + `serial-getty@ttyGS0` 免密救援）及 USB NCM/RNDIS 虚拟网卡（独立网段 `172.16.73.1/24`、序列号 `m16sp-m1973`，避免与宿主机其它开发机冲突）。
   - Wi-Fi 自动联网 + `m16sp-wifi-manager` Reboot-to-AP 应急救援热点（`M16SP-Setup-AP` / `10.42.0.1` Captive Portal，内部后端监听 `:8089` 由 `nginx :80` 反代，与相机 `:8088` 零冲突）。
   - Remoteproc（MPSS/ADSP/CDSP/SLPI）与 `qrtr-ns` / `rmtfs` / `pd-mapper` / `tqftpserv` 完整编排，配套 Flyme 原厂固件提取脚本与清单。
2. **无屏功耗彻底下电 + 按需虚拟桌面**
   - 开机默认**禁用** `lightdm` 与 `rustdesk` 自启，保持最低内存与待机功耗。
   - 按需远控时通过 `m16sp` 一键拉起 Xorg `Driver "dummy"`（1920×1080）+ Adreno 640 纯渲染节点（`/dev/dri/renderD128`，`msm.separate_gpu_kms=1`）+ LightDM 自动登录 + RustDesk。
   - **主动关闭 Bootloader 遗留显示供电**：不仅禁用 `mdss`/`dsi`，同时通过 `0004`（PM8150L WLED5 `default-brightness = <0>` 主动关闭升压）与 `0005`（`qcom-pm8150l-disp-bias` 主动校验并关闭/下拉放电 PM8150L `IBB`/`AB`/`OLEDB`/`LCDB`），杜绝无屏空载漏电与 OVP 风暴。
3. **PM8150B SMB5 硬件真旁路供电 & 70%–80% 电池保护**
   - `0003` 为上游 `qcom_smbx` 补入 PM8150B（SMB5）**精确寄存器步进**（`3.60 V + 10 mV/step`、电流 `50 mA/step`，规避 SMB2 换算过压风险），并实现标准 `charge_behaviour`（`auto` / `inhibit-charge` 清零 `0x1042` bit 0 切断电池充放回路同时保持 USBIN 直供 `VPH_PWR`），并保持旁路期间 USBIN 电压/电流 IIO 实时可读。
   - `0002`（`qcom_fg` PM8150B Gen4）直接同步查询 `pm8150b-charger` 实时状态，确保 `qcom-battery/status` 与 `pm8150b-charger/status` **严格一致**，杜绝旁路状态下误报 `Charging`。
   - `m16sp-battery-guard` 守护进程每 10 秒巡检并支持三态模式（`auto` 70–80% / `bypass` 强制旁路 / `full` 允许充满 100%）。
4. **后置主摄按需抓拍（闲置零功耗）+ NFC**
   - `0006` 移植 SM8150 Titan 175 CAMSS（4 CSIPHY v1.1 / 4 CSID / 4 VFE + `camnoc_axi` 400MHz + VFE genpd 引用计数修复）。
   - `0007` 编写 Sony IMX586 V4L2 CCI 驱动（4000×3000 10-bit 4-in-1 binning，500ms autosuspend，未抓拍时电源与时钟全为 `disabled / off-0`）。
   - 轻量 C 抓拍工具 `m16sp-cam-snap` + 常驻按需 HTTP 服务 `m16sp-cam-http`（`:8088`，提供 `/health`、`/snapshot`、`/` 网页预览，闲置零句柄）。
   - NXP PN553 NFC（`nxp,nxp-nci-i2c`，GPIO 41/47/48 引脚已从原厂 DTB 核实）支持 `rfkill` 开关控制。
5. **统一控制台脚本 `m16sp`（别名 `meizu`）**
   - 紧凑单屏 0–9 菜单，所有选项括号内实时显示硬件状态（桌面/RustDesk、充电旁路三态、电量与电流、相机 `:8088`、射频/省电、音量、系统总览、软重启 Fastboot/Recovery）。

---

## 目录结构

```text
├── .github/workflows/
│   ├── kernel-upstream.yml   # Linux v7.3.7 内核 + DTB + modules + rescue initramfs + boot-rescue.img
│   └── rootfs.yml            # Debian 13 ARM64 rootfs + m16sp-cam-snap + boot-debian.img + userdata-debian.simg
├── configs/
│   └── m16sp.fragment        # SM8150 / Meizu 16s Pro 内核配置片段
├── dts/
│   └── sm8150-meizu-m1973.dts # 首个可编译无头 DTS（含 [待真机实测确认] 明确标注）
├── initramfs/                # 极简 Alpine musl BusyBox 救援 initramfs (/dev/ttyGS0)
├── patches/                  # 0001–0008 零冲突内核补丁（均通过 Linux v7.3.7 git apply --check）
├── rootfs-integration/       # Debian 13 集成文件（m16sp、battery-guard、相机 C/HTTP、Wi-Fi 门户、X11 dummy、systemd）
├── tools/                    # 真机到货备份、固件提取、DTBO 反编译、SHA-256 安全刷写与体检脚本
└── docs/
    ├── STAGE1_RESEARCH.md    # 阶段 1 硬件与主线生态调研报告
    ├── FIRMWARE_MANIFEST.md  # Flyme 原厂固件提取清单
    └── BRINGUP_CHECKLIST.md  # 阶段 4 到货即刷分步指南与全量体检清单
```

---

## 安全与部署铁律

1. **Debian 13 merged-usr 规范**：`/lib` 为指向 `usr/lib` 的符号链接，解压内核模块包**一律解压到 `/usr/`**（`tar -xzf modules.tar.gz -C /usr/`），**严禁**直接解压到 `/`。
2. **禁止直接操作 `/dev/mem`**：所有时钟、调节器、PMIC 与外设控制一律走标准内核驱动与 sysfs/regulator/power_supply 接口。
3. **boot 分区安全刷写**：先用 `fastboot -s <SERIAL> boot boot-rescue.img` 非破坏性内存启动验证，确认后再经 `/dev/disk/by-partlabel/boot` 刷写并做全量 SHA-256 读回校验（参见 `tools/flash-boot-safe.sh`）。
4. **多机防误操作**：宿主机脚本强制传入 `--serial <MEIZU_SERIAL>`，内置拦截保护避免误碰同宿主机其它开发设备。
5. **仓库无个人凭据**：不提交任何个人 SSH 私钥、Wi-Fi 密码或私有厂商固件二进制；首次登录后请立即修改默认初始密码并写入个人公钥。

---

## 许可证

- 内核补丁与驱动代码遵循 [GPL-2.0-only](COPYING)。
- 设备树（DTS）遵循 BSD-3-Clause / GPL-2.0 双许可。
