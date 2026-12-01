# 阶段 4：Meizu 16s Pro（`m1973`）“到货即刷”指南与全量验证清单

> **多机防误操作铁律**：本宿主机同时连接有其它开发设备（如 `mi6` / `192.168.31.6` / `/dev/cu.usbmodem21201` 与 `r11` / `192.168.31.11` / `/dev/cu.usbmodemr11t_arch1`）。执行任何 `adb`、`fastboot`、`screen` 或 `ssh` 操作前，**必须先确认 Meizu 16s Pro 自己的独立序列号 `<MEIZU_SERIAL>`**，所有命令必须显式携带 `-s <MEIZU_SERIAL>`。

---

## 第一步：确认设备身份与全量安全备份（刷机前必做）

1. 将已解锁 Bootloader 的 Meizu 16s Pro 通过 Type-C 连接宿主机，确认设备序列号：
   ```bash
   fastboot devices
   # 记录新出现的 Meizu 16s Pro 序列号为 MEIZU_SERIAL
   export MEIZU_SERIAL="<填入真实序列号>"
   ```
2. 核对分区布局（确认 A-only 还是 A/B）及解锁状态：
   ```bash
   fastboot -s "$MEIZU_SERIAL" getvar all 2>&1 | tee m1973-fastboot-vars.txt
   grep -E 'product|slot-count|current-slot|unlocked|partition-size:(boot|dtbo|userdata|vbmeta)' m1973-fastboot-vars.txt
   ```
3. 启动临时 TWRP（或开启原厂 root ADB），运行安全备份脚本对核心分区做 **双侧 SHA-256 校验备份**（`boot`、`dtbo`、`vbmeta`、`persist`、`modem`、`dsp`、`bluetooth`、`fsc`、`fsg`、`modemst1`、`modemst2`、`misc`、`recovery`）：
   ```bash
   ./tools/backup-partitions.sh --serial "$MEIZU_SERIAL" --out ./stock-backups/m1973-stock
   ```
4. **验证备份哈希无误并异地留存**后，再继续下一步。

---

## 第二步：从原厂镜像核对 `[待真机实测确认]` 硬件参数

在宿主机运行离线反编译审计脚本：
```bash
./tools/inspect-stock-dtb.sh ./stock-backups/m1973-stock
```
逐项核对以下 5 处硬件参数（并与 `dts/sm8150-meizu-m1973.dts` 对照）：

1. **`boot.img` 头格式**：检查 `header_version`（0 / 1 / 2）、`pagesize`（4096）、`kernel_offset`、`ramdisk_offset`、`tags_addr`、`os_version`。若实测为 `header_version >= 1`，同步调整 `.github/workflows/{kernel-upstream.yml,rootfs.yml}` 中的 `mkbootimg.py` 参数。
2. **`reserved-memory`**：比对 `stock-backups/m1973-stock/proc-iomem.txt` 与 `decompiled/runtime_00.dts` 中的全部 PIL 保留区间（特别确认 `cont_splash@9c000000`、`cdsp_sec@a4c00000`、`tz_extra@89d00000`）。
3. **无屏显示供电轨**：在 `decompiled/dtbo_*.dts` 中检索 `oledb`、`lcdb`、`qcom,amoled`、`panel0` 与外置 OLED PMIC 使能 GPIO，确认 `pm8150l_disp_bias` 与 `pm8150l_wled` 覆盖了全部显示供电。
4. **NFC 与音量键**：检索 `pn553`/`nq-nci` 核对 I2C 总线（预设 `i2c9@a84000` 地址 `0x28`）和 GPIO（已从 base DTB 确认 41/47/48）；检索 `vol_up` 核对音量上键 GPIO。
5. **后置主摄 IMX586 与音频 Smart PA**：
   - 从 `decompiled/dtbo_*.dts` 提取 `cam-sensor`（IMX586 的 `cci` 通道、`csiphy` 索引、`reset` GPIO、`ext_twl80125@50` 各 LDO 输出及 VCM/OIS I2C 地址），确认无误后再将 `dts/sm8150-meizu-m1973.dts` 中 `imx586` 节点改为 `status = "okay"`。
   - 从原厂 `/vendor/etc/mixer_paths*.xml` 与 `dtbo` 确认双扬声器 Smart PA 型号（如 CS35L41 / TFA98xx）与 MI2S 路由，补全 ALSA UCM2。

---

## 第三步：非破坏性 `fastboot boot` 先验测试（绝不先覆盖 `boot` 分区）

从本仓库 GitHub Actions 下载最新绿灯产物：
- `m16sp-kernel-v7.3.7`：`boot-rescue.img`、`Image`、`sm8150-meizu-m1973.dtb`、`modules.tar.gz`
- `m16sp-debian13-rootfs`：`boot-debian.img`、`userdata-debian.simg`

先使用**纯内存临时引导**测试 `boot-rescue.img`（不改动手机任何分区，重启即回原系统）：
```bash
./tools/flash-boot-safe.sh \
  --mode fastboot-boot \
  --serial "$MEIZU_SERIAL" \
  --image ./boot-rescue.img
```

等待约 10–20 秒后，在宿主机检查新出现的 USB 串口与 NCM 网卡：
```bash
ls /dev/cu.usbmodem*   # 注意识别 Meizu 16s Pro 新出现的端口，绝不碰 usbmodem21201 / usbmodemr11t_arch1
screen /dev/cu.usbmodem<MEIZU_PORT> 115200
```
在救援 Shell 中快速确认：
- `dmesg | grep -iE 'pm8150l-disp-bias|wled|pm8150b|ufs|dwc3'`（确认 UFS 识别、无屏显示升压已主动下电、无 OVP/报错风暴）
- `ls -la /dev/disk/by-partlabel/`（确认 `boot` 与 `userdata` 分区标签）

---

## 第四步：刷入 Debian 13 根文件系统与内核（含 SHA-256 校验）

确认 `fastboot boot boot-rescue.img` 串口可用后，进入正式刷写：

```bash
# 1. 刷入 Debian 13 ARM64 稀疏根文件系统到 userdata 分区
# （注意：此操作会清空 Android 用户数据，确保第一步已完成备份）
fastboot -s "$MEIZU_SERIAL" flash userdata userdata-debian.simg

# 2. 先用 fastboot boot 临时引导 Debian 13 验证可挂载 rootfs 并拿到 ttyGS0 + USB NCM
./tools/flash-boot-safe.sh \
  --mode fastboot-boot \
  --serial "$MEIZU_SERIAL" \
  --image ./boot-debian.img

# 3. 确认 Debian 13 正常启动后，再刷写 boot 分区（或进系统后用 block-flash 读回校验）
./tools/flash-boot-safe.sh \
  --mode fastboot-flash \
  --serial "$MEIZU_SERIAL" \
  --image ./boot-debian.img \
  --part boot
fastboot -s "$MEIZU_SERIAL" reboot
```

> **若后续在 Debian 系统内热更新内核**：必须通过真实分区标签并做全量 SHA-256 读回校验：
> ```bash
> sudo /usr/local/sbin/m16sp-flash-boot-safe --mode block-flash --image /tmp/boot-debian.img --part boot
> ```
> **若需手工安装内核模块包**（严格遵守 Debian 13 merged-usr 规范）：
> ```bash
> ls -ld /lib   # 必须确认 /lib -> usr/lib
> sudo tar -xzf modules.tar.gz -C /usr/
> sudo depmod -a "$(uname -r)"
> ```

---

## 第五步：首次登录、提取原厂固件与网络配置

1. **串口或 USB NCM 登录**（Meizu 16s Pro 独立网段 `172.16.73.1/24`）：
   ```bash
   ssh root@172.16.73.1   # 初始临时密码见 CI MANIFEST.txt，登录后立刻执行 passwd 修改！
   ```
2. **立即修改密码并配置个人 SSH 公钥**：
   ```bash
   passwd root
   passwd m16sp
   mkdir -p ~/.ssh && chmod 700 ~/.ssh
   # 将本机公钥写入 ~/.ssh/authorized_keys
   ```
3. **只读挂载原厂分区并提取 Flyme 固件到 `/usr/lib/firmware/`**：
   ```bash
   mkdir -p /mnt/stock/{firmware_mnt,bt_firmware,dsp,vendor}
   mount -o ro /dev/disk/by-partlabel/modem     /mnt/stock/firmware_mnt
   mount -o ro /dev/disk/by-partlabel/bluetooth /mnt/stock/bt_firmware
   mount -o ro /dev/disk/by-partlabel/dsp       /mnt/stock/dsp
   mount -o ro /dev/disk/by-partlabel/vendor    /mnt/stock/vendor
   # 运行固件提取脚本（或同步后执行）
   bash /path/to/tools/extract-stock-firmware.sh /mnt/stock /usr/lib/firmware
   umount /mnt/stock/*
   systemctl restart rmtfs remoteproc-mss remoteproc-pas
   ```
4. **配置 Wi-Fi（或验证 Fallback AP 救援门户）**：
   ```bash
   nmcli dev wifi connect "<SSID>" password "<PASSWORD>" ifname wlan0
   ```
   若断网超过 105 秒（45s 宽限 + 60s 断网检测），设备将自动重启并发射救援热点 `M16SP-Setup-AP`，手机/电脑连接后访问 `http://10.42.0.1` 即可图形化配网。

---

## 第六步：上机全量体检命令清单

在 Meizu 16s Pro 上直接执行内置一键体检脚本：
```bash
sudo /usr/local/bin/m16sp-healthcheck
```

并重点逐项验收以下 6 条核心红线：

1. **无屏显示下电验收**：
   ```bash
   dmesg | grep -iE 'pm8150l-disp-bias|wled'
   grep -E 'pm8150l_(ibb|ab|oledb|lcdb)|vreg_l14a|vreg_l8c' /sys/kernel/debug/regulator/regulator_summary
   # 预期：全部显示 disabled / use=0，且 /proc/interrupts 中 wled OVP 中断计数为 0
   ```
2. **硬件真旁路供电 & 状态一致性验收**：
   ```bash
   # 切换强制旁路（可通过 m16sp 菜单项 2 或命令行）
   sudo m16sp charge bypass
   cat /sys/class/power_supply/pm8150b-charger/charge_behaviour   # 预期: auto [inhibit-charge]
   cat /sys/class/power_supply/pm8150b-charger/online             # 预期: 1
   cat /sys/class/power_supply/pm8150b-charger/status             # 预期: Not charging
   cat /sys/class/power_supply/qcom-battery/status                # 预期: Not charging（与充电器严格一致！）
   cat /sys/class/power_supply/qcom-battery/current_now           # 预期: 接近 0 mA（约 ±15 mA）
   cat /sys/class/power_supply/pm8150b-charger/voltage_now        # 预期: ~5000000 uV（旁路期间仍实时可读）
   # 恢复自动 70–80% 保护
   sudo m16sp charge auto
   ```
3. **无头低功耗桌面策略验收**：
   ```bash
   systemctl is-enabled lightdm rustdesk   # 预期均为 disabled 或 not-found
   ls -la /dev/dri/renderD128              # 预期存在（Adreno 640 纯渲染节点）
   ```
4. **后置相机 `:8088` 按需抓拍 & 闲置零功耗验收**：
   ```bash
   sudo systemctl start m16sp-cam-http
   curl -s http://127.0.0.1:8088/health
   # 确认未请求 /snapshot 时 CAMSS 电源域与相机调节器为 off-0 / disabled：
   grep -iE 'titan|ife' /sys/kernel/debug/pm_genpd/pm_genpd_summary
   grep -iE 'cam_main|vreg_l1c' /sys/kernel/debug/regulator/regulator_summary
   # 触发一次抓拍后再等待 2 秒复查，确认全部自动回到 off-0 / disabled：
   curl -fsS http://127.0.0.1:8088/snapshot -o /tmp/test-snap.jpg && ls -lh /tmp/test-snap.jpg
   ```
5. **NFC 与射频可控验收**：
   ```bash
   ls -la /sys/class/nfc/nfc0
   rfkill list
   ```
6. **控制台交互与免按键软重启验收**：
   ```bash
   sudo m16sp          # 验证 0-9 紧凑单屏菜单与括号实时状态显示
   # 确认 PON 软重启可直达 fastboot（无须物理按键）
   # sudo reboot-fastboot
   ```
