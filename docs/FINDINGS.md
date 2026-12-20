# Meizu 16s Pro（m1973）主线启动攻坚：实测数据与结论汇总

> 本文合并了项目三个阶段（① 早期调研 ② 屏幕涂色/条码探针 v23–v62 ③ pstore 盲传实验框架 T0–H3）里**所有经过真机或仿真确认的技术事实**，以及踩过的坑和遗留问题。
> 项目于 2026-12-20 停止；主线 Linux **没有**启动成功。所有"已验证"字样都指在这台真机（`hui`，SM8150-AC）上刷写过。

---

## 1. 设备与平台

- 机型：Meizu 16s Pro（`m1973` / `hui`），高通 `msmnile` / **SM8150-AC**（骁龙 855 Plus），Android 10 / Flyme 9.21.11.18 beta 基线。
- 分区：**A-only（非 A/B）**：`boot` 96 MiB、`recovery`（原厂 / 第三方 SHRP=TWRP 3.4.0-0）、`dtbo` 24 MiB、`misc` 1 MiB、`vbmeta` 等。
- bootloader 已解锁（`verifiedbootstate=orange`）。**`fastboot boot` 在本机不可用**（不能临时引导，只能刷分区再重启）。
- 原厂内核 `4.14.83-perf+`：`CONFIG_KEXEC` 未开、`CONFIG_MODULE_SIG_FORCE=y`（不能加载未签名模块）、`CONFIG_DEVMEM` 未开 → **没有任何"在原厂系统里加载任意代码"的途径**，一切实验只能靠刷 `boot` / `recovery` 分区镜像。

---

## 2. 启动镜像格式与关键地址

### 2.1 原厂 boot/recovery 镜像

- 外层是 20 字节魅族专用头：16 字节魔数 `UNCOMPRESSED_IMG` + u32 LE 内核区长度。**不是标准 Android boot.img，也不是 gzip**。
- ABL 把 20 字节之后的内容整块拷到 **`0x80080000`**；设备树必须紧跟在被拷贝区域之后。
- 原厂内核 `Image` 37,152,780 字节，第一条指令是 `b +0x1b80000`，真正入口 **`ENTRY_RET = 0x81c00000`**；文件头 `[0x40, 0x800)` 是全零填充（T0 探针就放在 `0x80080040`）。
- `boot` 分区 = `/dev/block/sde11`（`/dev/block/by-name/boot`）。

### 2.2 主线 Image（v7.3.7，`Image-toff7`）

- text_offset = 0x80000，image_size = 0x2b80000，`_end = 0x82c00000`。
- 链接虚拟地址（LVA）= 文件偏移 + `0x2b80000`；运行物理地址 = LVA + `0x7d500000`；加载物理基址 `0x80080000`。
- 关键符号（LVA）：

| 符号 | LVA | 运行时 PA |
|---|---|---|
| `_text` / `_stext` / `_etext` | 0x2b80000 / 0x2b90000 / 0x3e40000 | 0x80080000 / 0x80090000 / 0x81340000 |
| `primary_entry` | 0x4d190f0 | 0x822190f0 |
| `__enable_mmu` | 0x4d195dc | 0x822195dc |
| `__primary_switch` | 0x4d19690 | 0x82219690 |
| `__primary_switched` | 0x4d291dc | 0x822291dc |
| `__pi_early_map_kernel` | 0x4d26094 | 0x82226094 |
| `__pi_map_range` | 0x4d26510 | 0x82226510 |
| └ `ldr x4,[x19]`（v58 fault 点） | 0x4d265d4 | 0x822265d4 |
| `__pi_init_idmap_pg_dir`（`__initdata_begin`） | 0x4e40000 | 0x82340000 |
| `__pi_ptes.2`（6 页） | 0x4e4a000 | 0x8234a000 |
| `__bss_start` | 0x5636000 | 0x82b36000 |
| `early_init_stack` 顶 | 0x56fc000 | 0x82bfc000 |
| `_end` | 0x5700000 | 0x82c00000 |
| 洞穴区（`.text` 尾零区） | 0x3e39000 | 0x81339000 |

- 启动顺序（按反汇编核对）：`primary_entry` → `__pi_create_init_idmap` → `init_kernel_el` → `__cpu_setup` → `__primary_switch` → **`__enable_mmu`（先打开 MMU，TTBR0 恒等映射，根表 0x82340000）** → `__pi_early_map_kernel(x0, x1=FDT)` → `__pi_map_range(map_fdt)` → …
- `__pi_map_range` 的 `ldr x4,[x19]` 只在 level 0/1、以及 level 2 非 2MB 对齐时执行（level 3 走 leaf 写路径，不经过该指令）。

---

## 3. T0 实测：bootloader 交接内核那一刻的现场

来源：`tools/harness/evidence/T0_record.bin` / `T0_decoded.txt`（2026-12-19，12 秒回到 SHRP）。

| 项 | 值 | 含义 |
|---|---|---|
| `SCTLR_EL1` | `0x00c00808` | **M=0、C=0、I=0**：MMU 关、数据/指令缓存关，只有对齐检查开着 |
| `x0` | `0x8397b000` | 原厂设备树；x1–x3 = 0 |
| `SP`（SPSEL=1） | `0x9ba2a110` | SP_EL0 = `0x9ff17000` 左右（每次启动略有浮动） |
| `DAIF` | `0x3c0` | 中断全屏蔽 |
| `VBAR_EL1` | `0x9fc04000` | ABL 的异常向量（不是 Kernel 自己的） |
| `TTBR0_EL1` / `TTBR1_EL1` | `0x9ff23000` 左右 / 0 | 残留页表基址 |
| `TCR_EL1` / `MAIR_EL1` / `CPACR_EL1` | `0x80803510` / `0xffbb4400` / `0x300000` | |
| `MPIDR_EL1` | `0x81000000` | 0 核，簇 1 |
| `MIDR_EL1` | `0x51df805e` | 高通 Kryo 4xx Silver（Cortex-A55 一类），ARMv8.2 |
| `CTR_EL0` | `0x8448004` | I/D cache line 都是 64 字节 |
| `CNTFRQ_EL0` | `0x124f800` | 计数器 19.2 MHz |
| `ID_AA64MMFR0/1` | `0x101122` / `0x10212122` | 44-bit PA，4K/16K 页 |
| `ID_AA64PFR0/1` | `0x11112222` / 0 | 无 BTI/SSBS/MTE |
| `DCZID` / `CCSIDR` / `CLIDR` | 4 / `0x70ffe07a` / `0xc3000123` | |

→ 结论：**不能拿 Unicorn 默认 CPU 模型去仿真主线真实早期代码**（CPU 差太多，MMU 打开后的路径 Unicorn 也不仿真）。

---

## 4. 不开 MMU 时的访存代价（T1 卡死原因的关键线索）

- 8192 次跨缓存行读（地址每次 +64）≈ 51932 个 19.2 MHz 计数周期 ≈ **2.7 ms**，即 **每次约 330 ns**；8192 次空循环仅 97 周期（~5 µs）。
- 按这个速度，T1 写记录的几万次访问只要几秒。**T1 是真卡死，不是慢。**
- 但"用无缓存方式 LZ4 解压 37 MB 原厂内核"要读几百万次、写几十万次，可能耗几十秒到几分钟 —— 这是后来 H2 卡死的主要嫌疑（未验证，H3 就是为测它而做）。

---

## 5. pstore 回传机制（真机已验证）

- 原厂设备树里有 `ramoops_region@9f800000`（`0x800000` 总区）：record 区 + console 区各 `0x40000`（512 KiB）。原厂内核 `CONFIG_PSTORE_RAM=y`，但它自己不往里写（`/proc/consoles` 只有 `ttyMSM0`）→ 干净的"信箱"。
- 记录区开头是 12 字节缓冲头 `{sig=0x43474244, start, size}`，后面是数据；**签名最后写**（被打断的探针不会留下"有效"记录）。
- pstore 导出的 `/sys/fs/pstore/console-ramoops-0` **只有数据部分、不含 12 字节头**；`decode_rec.py` / `run.py` 检测到开头不是签名时会自动补一个假头再解码。
- 流程（成功的那几次：T0、T2 的 M0/M1/M4、T1b）：刷 `boot` + 清空 `misc` → 手机 ~10–12 秒自己回到 SHRP（带 adb root）→ 校验 boot 分区 → 从 pstore 拉记录 → 解码；这些情况下无需按键、无需拍照。
- ⚠️ **自动回程不是无条件的**：探针一旦卡死（T1、T2 全量、M2、H1、H2），手机停在魅族 LOGO，不会自己回到 SHRP，必须人工长按电源 ~10 s 黑屏 → 电源 + 音量下 进 fastboot 再重刷。探针的异常向量只能兜住"同步异常可跳过"的情况，兜不住直接把 SoC 卡死的操作（M2 连记录都没留下就是例子）。

---

## 6. mainline 早期故障（屏幕涂色 / 条码探针阶段，2026-12-19 白天）

### 6.1 现象

v7.3.7 内核在 `__pi_early_map_kernel → __pi_map_range` 阶段死亡，屏幕无输出、串口不可用。
当时手段：往帧缓冲（`0x9c000000`，1080×2232×4）涂色 / 画 32-bit 条码行，再拍照解码（现已弃用，代码已删除）。

### 6.2 v58 抓到的异常现场（三张照片解码一致）

| 项 | 值 |
|---|---|
| `ESR_EL1` | `0x96000005`（EC=0x25 同 EL 数据中止、读、DFSC=5 = **translation fault, level 1**） |
| `FAR_EL1` | `0x00000001_04f3cf90` |
| `ELR_EL1` | `0x822265d4` → LVA `0x4d265d4` = `__pi_map_range` 的 `ldr x4,[x19]` |
| `SPSR_EL1` | `0x600003c5` |

底色是绿（`__pi_early_map_kernel` 入口站点的颜色），而 `map_range` 返回后的站点颜色（青）没出现 → 异常发生在 `__pi_early_map_kernel` 调 `map_range` 返回之前（即 `map_fdt` 的调用内）。

### 6.3 v60 实测的入参

`x1=0x8545d000`（FDT），`x2=0x8565d000`（FDT+2MB），`x3=0x8545d000`，`x6=0x82340000`（根页表），`x21=0x82340000`，`x0=0x82bfbff8`（= sp+0x88，栈顶 0x82bfc000）。自洽性检查全通过。

### 6.4 未解开的矛盾

按 v60 参数写模拟器（`sim`）逐条模拟 `__pi_create_init_idmap` + `map_fdt` 的 `map_range`，**全程无 fault**，与 v58 实测矛盾：

- `FAR = 0x1_04f3cf90`：TTBR0 恒等映射下 `>>30 & 0x1ff = 4`，L1[4] 空 → level 1 fault 自洽；
- 但 `ldr x4,[x19]` 的 x19 按 start=0x8545d000 推算只能是 `0x82340000`(L0[0])、`0x82341010`(L1[2])、`0x82342150`(L2[42])、`0x82342158`(L2[43])，而 `0x1_04f3cf90` 的低 12 位 0xf90 → idx 498，意味着当时的 tbl 基址是 `0x1_04f3c000`（与任何合理值都差很远）。巧合：`0x104f3cf90 − 0x82340000 = 0x82bfcf90`（正好在 `early_init_stack` 顶上方 0xF90）。
- 可能方向（都未验证）：① bootloader 没整份拷贝 Image / 页表内存初始并非全 0，`desc==0` 判定失效沿垃圾指针下钻；② v60 寄存器读数是另一个时刻的，或 v58 现场被污染；③ 其它。
- 注意：v60 屏幕只有 `ve` 站点绿色 + `P1` 预画（先画后调 `bl`），**无法区分"map_range fault 了但被静默 handler 吞掉"和"根本没 fault"**。

### 6.5 v61/v62 的事故（教训）

- v61 的 `paintvals` C 函数无条件恢复 SCTLR（`s |= 1` 开 MMU），而它在 `create_init_idmap` 阶段（**MMU 本来是关的**）就会被命中 → 强行开 MMU → 无限重启 / 快速闪黑白格。**恢复 SCTLR 必须精确还原原值**。
- v62 修正后仍是黑白格闪屏，之后被用户叫停；v62 是否生效未确认。然后才转向 §7 的 pstore 盲传框架，彻底弃用屏幕涂色/拍照。

---

## 7. pstore 盲传实验框架（`tools/harness/`）的记录

### 7.1 设计

- boot 镜像 = `UNCOMPRESSED_IMG` 头 + [**内核区**：待测内核（入口第一条指令改成 `b` 跳到洞穴） + 零填充 + **LZ4 压缩的原厂内核 blob**（带魔数与校验）+ 主线 DTB] + 原厂 dtb tail + SHRP ramdisk。
- **洞穴（cave）**：放内核镜像里（MMU 开关都能执行）。stage 0 入口钩子：先做 `dc civac` sweep + `ic iallu`，把 bootloader 交接现场存进 `BOOT_PA=0x9f87f000`，装自己的异常向量（`CAVE_VBAR`），把 **stage 2** 拷到 ramoops 区 `ST2_PA=0x9f840000` 的 C 代码（栈顶 `0x9f87f000`）。
- **stage 2（C）**：写 TLV 记录（STATE/MEM/FAULT/LOG/SUM/HANDOFF/FOUND…）、校验和、内存快照、找 blob、LZ4 解压、把原厂内核交回去。
- **三个实验模式**：
  - `--host stock --mode probe`：T0，最小只读探针。
  - `--host stock --mode probe2`：T2，容错探针（`--steps` 掩码），异常跳过继续，见 §7.3。
  - `--host stock --mode resume`：记录完原样跳回原厂内核（T1 / T1b / H3）。
  - `--host stock --mode handoff`：记录完 LZ4 解压回原厂内核再交接（H1 / H2）。
  - `--host mainline --stop 0/1/2`：主线内核（T4），**从未上板**。
- 每次构建自动跑 `hosttest`（Mac 上原生执行 stage 2 C 代码）与 `emu.py`（Unicorn 逐指令仿真 MMU 关着的路径）。

### 7.2 上板记录（全部结果见 `tools/harness/evidence/builds_2026-12-19.json`）

| 镜像 | 模式 | 结果 |
|---|---|---|
| T0 | probe | ✅ 成功，12 s 回 SHRP，504 B 记录 |
| T1 | resume | ❌ 卡魅族 LOGO（人工救回 fastboot）；stage0 的 `dc` sweep 范围 `[0x80080000,0x86000000)` 覆盖到保留区 |
| T2（`--steps 0x7f`） | probe2 | ❌ 卡死无记录（人工救回 fastboot） |
| M0（`--steps 0`） | probe2 | ✅ 512 B 记录：仅快照+返回 |
| M1（`--steps 0x3`） | probe2 | ✅ 640 B 记录：`ic iallu` + `tlbi vmalle1` 安全 |
| M2（`--steps 0x7`） | probe2 | ❌ 无记录、卡死（人工救回 fastboot）：**加上读 `ADDR_TABLE` 那 12 个保留区地址 → 卡死** |
| M3（`--steps 0xF`） | probe2 | 仅构建（含读+dc），未上板 |
| M4（`--steps 0x63`） | probe2 | ✅ 960 B 记录：跳过读/dc 保留区后，ramoops 区读写、从 ramoops 执行、切栈、4096 行无缓存拷贝（43310 ticks ≈ 2.26 ms）、放开 `DAIF.A` 全部安全 |
| T1b（sweep 只扫镜像自身） | resume | ✅ 168,928 B 记录、`no problems found`、校验和全对、约 10 s 回 SHRP |
| H1 | handoff | ❌ 卡 LOGO（人工救回 fastboot）：第一版 `st2_handoff` 把 VBAR/TTBR0/TCR/MAIR 清零了 |
| H2 | handoff | ❌ 卡 LOGO ≥95 s（人工救回 fastboot）：改回 bootloader 原来的 VBAR/TTBR0/TCR/MAIR（`sys[5]`），显式重刷并核对仍卡死 |
| H3 | resume + `--check-handoff` | 只构建 + 仿真通过（先 LZ4 解压+校验并记 `t_lz4/t_sum`，再走 resume 回程），**未上板** |
| T4（mainline stop 0/2） | mainline | 只构建，未上板 |

### 7.3 已知"安全 / 会死"清单（这台机 + 这套镜像布局下）

- **安全**：`ic iallu`、`tlbi vmalle1`、往 ramoops 区写/读、从 ramoops 区取指执行、栈放 ramoops 区、无缓存跨行拷贝、放开 `DAIF.A`、`dc civac` sweep 镜像自身范围（`[0x80080000, 镜像尾)`）。
- **会死**：`dc civac` sweep 覆盖到 `0x86000000`（含保留区）；读 `ADDR_TABLE` 里的保留区地址（`hyp_mem@0x85700000`、`xbl_aop_mem@0x85e00000`、`smem@0x86000000`、`removed_regions@0x86200000`、`camera_region@0x8b700000`、`modem_region@0x8d800000`、`continuous splash@0x9c000000`、`qseecom_region@0x9e400000`、`mzversion_region@0x9f880000`、bootloader vectors@0x9fc04000、TTBR0 页表@0x9ff23000、设备树@0x8397b000）。M2 加了读就死，所以**至少其中之一（很可能多个）在无 MMU/无缓存状态下读写或 dc 会触发异常/死机**。具体是哪个地址没来得及细分。

### 7.4 遗留的坑与修正（都已写进源码注释）

- **`SP_EL0` / `SP_EL1` 正在使用时读写自己是 UNPREDICTABLE**（Unicorn 直接报未定义异常）：只能读"空闲"的那个 bank，要写先切 SPSEL。
- stage 2 "移交原厂内核"的代码不能放洞穴里：解压原厂内核会把洞穴覆盖掉 → 放 `ST2_PA=0x9f840000` 的独立区域。
- `ld.lld` 里 `nm` 给出的洞穴符号是相对洞穴基址的，宏里表达式要加括号。
- Unicorn 不能仿真 MMU 打开后的路径，也不走异常向量；异常处理路径只能真机测（所以才有 T2 的容错探针）。
- 刷 `boot` 之前先 `fastboot erase boot`（清掉上一个更大镜像的 AVB 尾巴）；`Fetching super … FAILED unknown command` 无害。
- zsh 变量不会按空格拆词：多步 fastboot 命令要写成 `#!/bin/bash` 脚本。

---

## 8. 未验证 / 留给后来者的清单

1. **主线内核的真实死因**：旧探针的 v58 数据 vs 模拟矛盾未解；新框架的 T4（`--host mainline --stop 2`）已构建（`mainline_stop0_s0`/`mainline_stop2_s2` 及后续 T4a/T4x），设计用途是在 `__primary_switched` 前用故意 fault 抓下第一处异常的 ESR/FAR/ELR + 全部通用寄存器 + 页表快照，**没上过板**。
   - 第一步建议先用 `--stop 0`（快照后直接 handoff，测试 mainline 设备树 + handoff 路径），成功后再 stop 1 / stop 2。
2. **handoff 为什么卡死**：H2 之后怀疑是"无缓存 LZ4 解压 37 MB 太慢"（§4），H3（`--mode resume --check-handoff`）就是为此做的计时体检，**没上板**。若 H3 显示解压/校验只要几秒，则要重新查 `st2_handoff` 的寄存器/缓存/`tpidr_el1`/`par_el1` 等进入状态。
3. **主线设备树保留内存的差异**（对比原厂 DTB）：原厂 `0x85e00000+0x140000`（xbl_aop_mem）vs 主线写的 `0x85d00000+0x140000`；原厂 `0x86200000+0x5500000` 被主线拆成 `0x86200000+0x3900000` + `0x89b00000+0x200000` + `0x89d00000+0x1a00000`；`0x85e40000..0x85f00000` 原厂保留而主线没保留。内存 bank 两者一致。是否和早期故障相关：未验证。
4. **`patches/0001–0010`、`configs/`、`dts/`、`rootfs-integration/`、`initramfs/`、`.github/workflows/`**：只为完整 Debian 无头系统准备的代码与配置（CI 编译通过），**从未在真机验证**。若以后主线能启动，这些是最先要重审的部分（尤其 Wi-Fi：WCN3998 / `ath10k_snoc` 固件与稳定性）。

---

## 9. 附：原厂系统恢复（2026-12-20 真机验证）

刷回 `boot`/`misc`/`dtbo` 原厂备份 + `recovery` 刷 SHRP/TWRP（带 adb root）后，手机正常启动 Flyme（`sys.boot_completed=1`），`adb reboot recovery` 进入 TWRP 3.4.0-0（`ro.boot.mode=recovery`、`adb root` 可用、内核 `4.14.83-perf+`）。
本项目全程只写过 `boot`、`recovery`、`dtbo`、`misc` 四个分区；`vbmeta`、`bootbak`、`persist`、`modem`、`userdata`、`system`、`vendor` 从未触碰。