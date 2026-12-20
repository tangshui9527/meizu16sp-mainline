# meizu16sp-mainline

Meizu 16s Pro（`m1973` / `hui`，高通 SM8150-AC）跑**上游主线 Linux v7.3.7 + Debian 13 ARM64** 的尝试记录与工具集。

> **结局（2026-12-20）：项目停止，主线 Linux 没有在这台机器上启动成功。**
> 手机已刷回官方 Flyme 9.21.11.18 beta，正常使用。放弃的原因：SM8150 的 Wi-Fi（WCN3998 / `ath10k_snoc`，依赖厂商固件与校准数据）在主线里很难做到稳定，而 Wi-Fi 对这个"无头服务器"目标又是刚需。
>
> 这里留下的不是一份成功教程，而是**在"没有串口、没有可用屏幕、不能拆机"的手机上做早期启动调试的一整套实测数据与工具**——如果你正在同一台（或同 SoC 的）机器上折腾主线内核，希望它能帮你省掉几百次白刷机。

---

## 一、真机验证做到了什么

以下都是**在这台手机上实际刷写并拿回过数据**的（证据在 `tools/harness/evidence/`）：

1. **量到了 bootloader 交接内核那一刻的完整现场（T0）**
   第一次以只读方式在原厂内核入口插 100 来条指令，把寄存器和系统寄存器写进 ramoops 区，再让原厂内核照常启动进 SHRP（带 adb root 的第三方 recovery），用 `adb` 取回。
   结果：`SCTLR_EL1 = 0x00c00808`（MMU/Cache/中断全关），`DAIF = 0x3c0`（中断全屏蔽），`x0 = 0x8397b000`（原厂设备树），`MIDR = 0x51df805e`（Kryo 4xx Silver / Cortex-A55 一类），`CNTFRQ = 19.2 MHz`，`SPSEL=1` 用着 SP_EL1 `0x9ba2a110`……完整表见 `docs/FINDINGS.md` §3。
2. **搭好了"无屏盲传"实验框架（`tools/harness/`），并在能正常结束的探针上验证了自动回传**
   不再靠涂屏/拍照：把钩子打进 boot 镜像，现场写 ramoops（`0x9f800000`），原厂内核自己启动进 SHRP，adb 从 `/sys/fs/pstore/console-ramoops-0` 取记录。成功的几次（T0、T2 的 M0/M1/M4、T1b）确实全程无需按键、无需拍照。
   ⚠️ **但它不是无条件全自动的**：探针一旦把手机卡死在魅族 LOGO（T1、T2 全量、M2、H1、H2 都发生过），手机不会自己回来，必须由人长按电源 → 电源+音量下救回 fastboot 再重刷。所以"自动"只对经过验证的操作集合成立，做新实验前要先用小步探针确认安全。
3. **用容错探针（T2，`probe2.S`）把"哪些机器操作在这台机上会死"一项项测了出来**
   探针带异常向量，出同步异常就记下 ESR/FAR/ELR 并跳过；`--steps` 掩码分组实测：
   - 安全：`ic iallu`、`tlbi vmalle1`、往 ramoops 区读写、从 ramoops 区取指执行、把栈切到 ramoops 区、4096 行无缓存拷贝（2.26 ms）、短暂放开 `DAIF.A`；
   - **会卡死：读 / `dc civac` 某些保留区地址**（`hyp_mem`、`xbl_aop_mem`、`smem`、camera/modem region、continuous splash、qseecom、`mzversion`、bootloader 向量表、TTBR0 页表……列表见 `probe2.S` 的 `ADDR_TABLE`）。这解释了 T1 为什么会卡死在魅族 LOGO。
   - 注意：探针的异常保护**防不住把整个 SoC 卡死的那种操作**——M2（加了读保留区）连一条记录都没写下来，手机直接卡死在 LOGO，最后靠人手动救回。
4. **T1b：完整的 stage 2（写记录 + 校验和 + 内存快照 + 找 blob）在真机跑通并成功回到原厂内核**
   把 T1 里覆盖到保留区的大范围 `dc` sweep 收窄成"只扫镜像自己"，手机在约 10 秒后自己回到 SHRP，带回 **168,928 字节**记录，`decode_rec.py` 报 **no problems found**，校验和全部对上（`evidence/T1b_record.bin`、`T1b_decoded.txt`）。**"在真机上跑 C 代码、把数据带回来、再原样跳回原厂内核"这条回程已经证明可行。**
5. **把主线内核的早期故障定位到了具体指令（条码探针阶段，v58）**
   主线 v7.3.7 在 `__pi_early_map_kernel → __pi_map_range` 的 `ldr x4,[x19]`（LVA `0x4d265d4`）取指时发生 **translation fault, level 1**：`ESR = 0x96000005`、`FAR = 0x1_04f3cf90`、`ELR = 0x822265d4`、`SPSR = 0x600003c5`。按现场寄存器逐指令模拟却复现不出来——这个矛盾**没有解开**（详见 `docs/FINDINGS.md` §6）。

### 没做到的部分（诚实版）

- **主线内核从未启动到第一行日志**。上板过的只有"原厂内核当宿主"的探针；`--host mainline` 的镜像（stop 0 / stop 2）只构建、只过了仿真，从未上板。
- **Handoff 回程没打通**：T1b 能回到原厂内核，但"把 LZ4 压缩的原厂内核（37 MB）原地解压回来再跳进去"的 H1/H2 都卡死在魅族 LOGO；H3（只解压+校验+计时，然后走 resume 回程）已构建并通过仿真，但项目停止前没有上板。卡死原因未定位，首要怀疑是**无缓存解压 37 MB 太慢**（无 MMU 时每次跨行读 ~330 ns）。
- **`patches/`、`configs/`、`dts/`、`rootfs-integration/`、`initramfs/`、`.github/workflows/` 全部是"为完整 Debian 无头系统准备好的代码和配置"，从未在真机上运行验证过**（CI 能构建出产物，但内核没启动过）。引用前请自行判断，别当成已验证的成果。

---

## 二、仓库地图

```text
├── README.md                 # 本文件：结论 + 仓库导航
├── docs/
│   ├── FINDINGS.md           # ★ 所有实测数据、结论、教训、遗留问题（最值得读）
│   ├── HARNESS.md            # 盲传实验框架怎么工作、怎么重新搭起来
│   ├── STAGE1_RESEARCH.md    # 早期调研：硬件、主线生态、boot.img 格式
│   └── FIRMWARE_MANIFEST.md  # Flyme 原厂固件 → Debian firmware 路径清单
├── tools/
│   ├── harness/              # ★ 真机验证过的 pstore 盲传框架（build/run/decode/emu/evidence）
│   ├── backup-partitions.sh  # 原厂分区全量备份
│   ├── flash-boot-safe.sh    # 带 SHA-256 读回校验的 boot 刷写
│   ├── extract-stock-firmware.sh / inspect-stock-dtb.sh / device-healthcheck.sh
│   └── mk-meizu-bootimg.py   # 手工打 boot 镜像（UNCOMPRESSED_IMG 格式）
├── configs/  dts/  patches/  # 主线内核配置 / 设备树 / 补丁（未真机验证）
├── initramfs/  rootfs-integration/  # Debian 13 集成（未真机验证）
└── .github/workflows/        # 内核与 rootfs 的自动构建（只验证了能编出来）
```

哪部分可信、怎么用：

- 想接着调试 → 先读 `docs/FINDINGS.md`，再读 `docs/HARNESS.md` 和 `tools/harness/README.md`。
- 只有 `tools/harness/` 里的**原厂宿主模式**里少数经过验证的组合真机跑通过（T0；T2 的 M0/M1/M4；sweep 收窄后的 T1b）；同一模式下换一组步骤就可能卡死（T2 全量、M2）。`--host mainline` 等其余全部算"参考草稿"，且没有任何一次卡死是框架自己救回来的。

---

## 三、如果你要接着做

按优先级：

1. 上板 H3（`--mode resume --check-handoff`）拿到 LZ4 解压/校验的耗时。如果确实慢到几十秒，那么 handoff 卡死就只是"等得不够久"或需要改成流式/分块；如果不是，再查 `st2_handoff` 的进入状态。
2. 上板 T4（`--host mainline --stop 2`），让框架在 `__primary_switched` 处抓下第一处异常的完整现场（ESR/FAR/ELR、全部通用寄存器、页表快照），把 §6 的矛盾了结。
3. 修主线的早期映射问题后，再谈 Debian、Wi-Fi（WCN3998）等上层问题——**Wi-Fi 是这项目的硬骨头**，建议先评估固件/校准数据能不能从原厂分区合法提取并在主线驱动上跑稳，再投入。

---

## 四、恢复原厂（给后来者）

这台机在原厂状态下是 A-only 分区、bootloader 已解锁。折腾前先备份原厂 `boot` / `misc` / `dtbo` 分区（`tools/backup-partitions.sh`）。恢复官方系统的实测步骤（2026-12-20 验证通过）：

```bash
# 手机进 fastboot（长按电源 ~10s 黑屏 → 电源 + 音量下）
fastboot -s <SERIAL> flash boot   boot.img        # 原厂备份
fastboot -s <SERIAL> flash misc   misc.img        # 原厂备份
fastboot -s <SERIAL> flash dtbo   dtbo.img        # 原厂备份
fastboot -s <SERIAL> flash recovery <带 adb root 的第三方 recovery>.img
fastboot -s <SERIAL> reboot
```

- `recovery` 分区里是第三方 recovery（TWRP 3.4.0-0 / SHRP，自带 adb root）；原厂 recovery 没有备份，也没有必要（它不带 adb）。
- `misc` 只是 bootloader 的"便签纸"（BCB），`dtbo` 是机型硬件描述的叠加层；这两个分区刷错才会出现"不认屏/不认触摸"之类的问题，刷回原厂备份即恢复。
- `vbmeta`、`bootbak`、`persist`、`modem`、`userdata` 等本项目从未触碰。

---

## 五、许可

内核补丁与驱动代码：GPL-2.0-only。设备树：BSD-3-Clause / GPL-2.0 双许可。仓库不包含任何厂商私有固件二进制、密钥或个人凭据。