# 阶段 1：Meizu 16s Pro（`m1973` / SM8150-AC）硬件与主线生态调研报告

> 调研日期：2026-12-01  
> 目标主线内核基线：**Linux Stable `v7.3.7`**  
> 原始硬件证据源：Meizu 16s Pro 原厂内核镜像（`Linux 4.14.83-perf+ (flyme@Mz-Builder-L21)` 内嵌 `IKCONFIG` + 反编译 469 KB 原厂 `sm8150` base DTB）、`wwrrj/android_device_meizu_m1973`、`xingrz/android_device_meizu_m1973`、`MoKee/android_kernel_meizu_sm8150`、以及 SM8150 主线社区实机工程（`sm8150-mainline`、`hotdog-linux-bringup`、`nura-g8x`）。

## 1. 身份与 Bootloader 规格

- **设备代号**：`m1973`（`meizu16sPro`），高通平台：`msmnile`（**SM8150-AC / SM8150 v2.0**，Snapdragon 855 Plus）。
- **DTB 标识**（原厂 `dtb_00.dts` 实证）：`qcom,msm-id = <339 0x20000>;`、`qcom,board-id = <0 0>;`。
- **分区布局**：**A-only（非 A/B）**——独立 `boot`（96 MiB）、`recovery`（64–96 MiB）、`dtbo`（24 MiB）、`cache`（512 MiB）、`system`（4 GiB）、`vendor`、`userdata`、`persist`、`modem`、`dsp`、`bluetooth`、`custom`、`misc`、`vbmeta`。（到货后仍需 `fastboot getvar all` 复核确认）
- **`boot.img` 参数**（TWRP / Lineage `m1973` BoardConfig 实证）：
  - `pagesize = 4096`
  - `base = 0x00000000`（内核加载偏移 `0x00008000`，ramdisk `0x01000000`，tags `0x00000100`）
  - 镜像格式：TWRP 设备树随附的原厂内核（Flyme 构建 `4.14.83-perf+`）经字节级检查为**未压缩** `Image`，外层是 20 字节原厂 `UNCOMPRESSED_IMG` 头（16 字节魔数 + u32 LE 内核长度 `0x0236e80c`），内核之后紧跟 2 个 DTB（469,480 字节 + 173 字节）；文件名虽为 `Image.gz-dtb`，但不是 gzip。ABL 是否接受本仓库 CI 产出的标准 gzip `Image.gz-dtb`：**`[待真机实测确认]`**（首次一律用 `fastboot boot` 临时引导验证，不先刷写；若不接受，需改为输出未压缩内核并加同样的 20 字节头）。
  - `BOARD_AVB_ENABLE := true`（存在 `vbmeta`）。解锁后能否 `fastboot boot`、刷写是否被 AVB 拦截、是否需对 `vbmeta` 刷空校验标志：**`[待真机实测确认]`**。真机 `boot` 分区内的镜像到货备份后再复核。

## 2. 原厂 `reserved-memory` 与上游比对

反编译原厂 `m1973` DTB 后，全部 PIL 远程处理器保留内存与上游 Linux `v7.3.7` `sm8150.dtsi` **逐字节一致**：

| 区域 | 起始地址 | 大小 | 上游 `sm8150.dtsi` 状态 |
| :--- | :---: | :---: | :--- |
| `hyp_mem` | `0x85700000` | `0x600000` | 一致 |
| `smem` | `0x86000000` | `0x200000` | 一致 |
| `removed_regions`（TZ+RMTFS） | `0x86200000` | `0x5500000` | 上游拆为 `tz_mem@86200000` (`0x3900000`) + `rmtfs_mem@89b00000` (`0x200000`)，本 DTS 增补 `tz_extra_mem@89d00000` (`0x1a00000`) 完整保护尾部 |
| `camera_mem` | `0x8b700000` | `0x500000` | 一致 |
| `wlan_mem` | `0x8bc00000` | `0x180000` | 一致 |
| `npu_mem` | `0x8bd80000` | `0x80000` | 一致 |
| `adsp_mem` | `0x8be00000` | `0x1a00000` | 一致 |
| `mpss_mem` | `0x8d800000` | `0x9600000` | 一致 |
| `venus_mem` | `0x96e00000` | `0x500000` | 一致 |
| `slpi_mem` | `0x97300000` | `0x1400000` | 一致 |
| `ipa_fw_mem` / `ipa_gsi_mem` / `gpu_mem` | `0x98700000`..`0x98717000` | `0x10000`/`0x5000`/`0x2000` | 一致 |
| `spss_mem` / `cdsp_mem` | `0x98800000` / `0x98900000` | `0x100000` / `0x1400000` | 一致 |
| `cont_splash_mem` | `0x9c000000` | `0x2400000` | 已写入 `sm8150-meizu-m1973.dts` |
| `qseecom_mem` | `0x9e400000` | `0x1400000` | 一致 |
| `cdsp_sec_mem` | `0xa4c00000` | `0x5000000` (80 MiB) | 已写入 `sm8150-meizu-m1973.dts`（注意大于 Xperia 的 `0x3c00000`） |

## 3. 核心外设硬件实证与上游支持矩阵

| 模块 | 硬件型号 / 原厂实证 | 上游 `v7.3.7` 状态 | 本仓库补丁 / 方案 |
| :--- | :--- | :--- | :--- |
| **PMIC** | PM8150 + PM8150B + PM8150L | 已上游 | 补全 `&pon` `mode-bootloader`/`mode-recovery` |
| **充电器 / 旁路** | PM8150B SMB5 (`QPNP_SMB5=y`) | `qcom_smbx` 仅有 SMB2 | `0003`：补入 SMB5 专用步进（3.60V+10mV、50mA）+ `charge_behaviour` 真旁路 + 安全初始化 |
| **电量计** | PM8150B Gen4 FG (`QPNP_FG_GEN4=y`) | 上游缺失 | `0002`：`qcom_fg.c` Gen4 ops + 实时同步 `pm8150b-charger` 状态防旁路误报 |
| **无屏显示断电** | 三星 AMOLED + PM8150L WLED5/IBB/AB/OLEDB/LCDB | 上游 WLED 不关零亮度；无 PM8150L bias 驱动 | `0004`（WLED 零亮度立即下电）+ `0005`（`qcom-pm8150l-disp-bias` 校验 `PERIPH_TYPE` 后主动下电并下拉放电） |
| **Wi-Fi / BT** | WCN3998 (`icnss` + `uart13` gpio43..46) | `ath10k_snoc` + `btqca` 上游可用 | `0001`（`ath10k` split A-MSDU 防崩溃） |
| **NFC** | NXP PN553（`PN553_DEVICES=y`，GPIO 41/47/48 上拉） | `nxp-nci-i2c` 上游可用 | 预置 `i2c9@28`，到货从 `dtbo` 复核总线/地址 |
| **后置主摄** | Sony IMX586 48MP + 外置相机 PMIC `ext_twl80125@50` (`i2c1`, gpio26) | 上游无 SM8150 CAMSS 及 IMX586 驱动 | `0006`（SM8150 Titan 175 CAMSS + genpd refcount）+ `0007`（IMX586 V4L2 CCI 驱动，闲置 500ms 断电）；到货核对 `dtbo` 供电轨后启用 |
| **音频** | FSA4480 (`i2c4@43`) + QDSP6 ADSP + Smart PA | FSA4480/QDSP6 上游可用 | 预编 `cs35l41` & `tfa989x` 模块，到货从 `dtbo`/`mixer_paths` 确定 Smart PA 型号后补齐 DTS/UCM2 |
| **触控 / 马达** | Goodix GTx8 + AW8697 线性马达 | 无屏场景无需启用触控 | 保持无屏最低待机功耗 |
