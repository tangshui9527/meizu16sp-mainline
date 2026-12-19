# 交接文档 — Meizu 16s Pro（m1973 / SM8150-AC）主线 Linux 启动攻坚

> **更新（2026-12-19 深夜）**：本文件记录的是「屏幕涂色 / 条码」探针阶段，这种观测方式已被用户叫停。现在的接手入口是 **`docs/HANDOFF_V2.md`**（数据写进 ramoops、由 pstore 带回 SHRP 的新实验框架，代码在 `tools/harness/`）。本文件 §4–§5 里关于 mainline 早期故障的线索仍然有效。

> 日期：2026-12-19 晚。作者交班时状态：手机里刷的是 **v62 探针镜像**；用户反馈「还是黑白格（快速闪过）」后要求暂停。
> 相关日志：`docs/BRINGUP_PROBE_LOG.md`（v23–v62 探针逐版记录）。

---

## 0. 一句话现状

目标：让真机启动主线 Linux v7.3.7 的 rescue initramfs（验收判据：init 把 `=====META v13` 写进 cache 分区 / 屏幕出现 fbcon 输出）。
**现状：卡在内核最早期的 `__pi_early_map_kernel`（early page-table mapping）阶段，尚未走到 init。**
UART/串口不可用，只能靠「往帧缓冲涂色 / 画条码 + 异常向量记录现场」观测。已把死亡点缩到 `__pi_map_range` 的 `ldr x4,[x19]`（0x4d265d4）发生 **translation fault level 1**（v58 现场）；但按 v60 实测寄存器值逐指令模拟 `map_range` 却**全程无 fault** —— 这个矛盾目前**未解**（见 §5）。v61/v62 新加的探针引发了重启循环/闪屏，修复（v62）后是否生效未确认（见 §4.4）。

---

## 1. 设备、备份、恢复 Android

- 机器：Meizu 16s Pro，代号 hui / m1973，SM8150-AC，内核 v7.3.7，4KB 页 / 48-bit VA（4 级页表）。
- fastboot 序列号：**`973QAEVP9D3HQ`**（⚠️ 另一台 `Z91QGEWQ22GTJ` 勿刷）。
- 原厂备份（含 README）：`/Users/tangshui/Desktop/hui-boot-backup-20261218/`
  `boot.img / misc.img / dtbo.img / boot-rescue-meizu.img / boot-rescue-meizu2.img`
- **回 Android**（随时可做，手机进 fastboot 后）：
  ```bash
  fastboot -s 973QAEVP9D3HQ flash dtbo  /Users/tangshui/Desktop/hui-boot-backup-20261218/dtbo.img
  fastboot -s 973QAEVP9D3HQ flash misc  /Users/tangshui/Desktop/hui-boot-backup-20261218/misc.img
  fastboot -s 973QAEVP9D3HQ reboot
  ```

---

## 2. 刷探针的完整流程（Mac mini）

```bash
# 0) 确认手机在 fastboot（每次叫用户回 fastboot 前都先跑这个）
fastboot devices            # 应看到 973QAEVP9D3HQ

# 1) 刷：dtbo(临时改过) + recovery(探针 Image) + misc(引导进 recovery) → 重启
fastboot -s 973QAEVP9D3HQ flash dtbo     /tmp/dtbo_t2.img
fastboot -s 973QAEVP9D3HQ flash recovery /tmp/rescue-variants/vNN/vNN-probeNN.img
fastboot -s 973QAEVP9D3HQ flash misc     /tmp/misc_bootrecovery.img
fastboot -s 973QAEVP9D3HQ reboot
# （flash 时出现 "Fetching super … FAILED unknown command" 无害）
```
重启后等 30 秒左右让用户拍照。屏幕内容由「最后一个涂色/条码探针」决定。

打包新探针镜像（在探针目录里执行；`Image-toff7` 是基准 Image）：
```bash
python3 tools/mk-meizu-bootimg.py --image Image-probeNN \
  --dtb /tmp/rescue-variants/dtb7_sym_mem_mp.dtb \
  --ramdisk /tmp/ir13.cpio.gz \
  --cmdline "$(cat /tmp/rescue-variants/cmdline_v10.txt)" \
  --out vNN-probeNN.img
```
`cmdline_v10.txt`（也已存 `tools/probes/analysis/`）：
`console=ttyMSM0,115200n8 earlycon=msm_geni_serial,0xa90000 androidboot.hardware=qcom androidboot.console=ttyMSM0 clk_ignore_unused msm.separate_gpu_kms=1 panic=10 loglevel=7 console=tty0 fbcon=font:TER16x32`

工具链（Mac）：`/opt/homebrew/opt/llvm/bin/{clang,ld.lld,llvm-objcopy,llvm-nm,llvm-objdump}`；`/opt/homebrew/bin/fastboot`。

---

## 3. 探针机制（看这一节就能接着干）

**基准镜像**：`Image-toff7`（44,784,128 B）。链接 LVA 基址 `0x2b80000`，**runtime = LVA + 0x7d500000**，加载物理基址 `0x80080000`。文件偏移 = LVA − 0x2b80000。

**探针套路**：在 `Image-toff7` 的 `.text`/`inittext` 里选一个站点点，把原指令改成 `b <stub>`；stub 代码放在镜像的空闲零区（`0x3e39000–0x3e40000`：`vec@0x3e3a000`，`handler/paintvals@0x3e3a800`，`probe stubs@0x3e3c000`）。stub 做完事再重放原指令、`b 站点+4` 跳回。

**涂色**（早期版本）：`x9..x13` 压栈 → 读 `SCTLR_EL1`，清 `M` 位 → `isb` → 用**物理地址**往帧缓冲 `0x9c000000 .. 0x9c932a00`（1080×2232×4）写纯色 → **把读到的原 SCTLR 原样写回** → `isb` → 恢复寄存器 → 跳回。
⚠️ 像素字 ABGR：`0xFF000000 | B<<16 | G<<8 | R`。常用色：绿(0,255,0) 青(0,255,255) 黄(255,255,0) 洋红(255,0,255) 橙(255,128,0) 紫(128,0,255) 蓝(0,0,255) 红(255,0,0)。**别用相近色（青/蓝易混，用户已经遇到过一次）**。
⚠️ **v61 的血泪教训**：C 版 `paintvals` 第一次写成了「`s &= ~1` 关 M → 涂色 → `s |= 1` 开 M」，在 MMU 本来开着的站点没问题，但同样的 stub 若在 `create_init_idmap` 阶段（**MMU 本来是关的**）被命中，就等于强行打开了 MMU → 立刻跑飞复位。**恢复 SCTLR 必须精确还原原值**（见 `tools/probes/v61/paint2.c`）。

**条码 + 异常向量（v58 起）**：
- `ve` 站点（`__pi_early_map_kernel` 入口 0x4d26094）：保存 x9–x13 → `msr vbar_el1, 0x3e3a000; isb` → 整屏涂绿 → 恢复 → 执行原指令（`sub sp,sp,#0x90`）→ 跳回。
- 向量表 `vec.S`（0x3e3a000）：16 个入口各 `b handler`。（v59 试过「trampoline 保存 x0..x30 → 调 C 函数 handler_c」但屏幕全绿没画出条码，原因未查，v60 退回纯 `b 1b` 静默死循环。）
- `handler.c`（v58，0x3e3a800）：读 `ESR_EL1 / FAR_EL1 / ELR_EL1 / SPSR_EL1 / SCTLR_EL1`，关 MMU，画 6 行条码：
  `bar_row`：32 列，每列宽 32px，x = 12+32j，行 y = 60 / 400 / 740 / 1080 / 1420 / 1760，行高 300，`bit ? 0xFFFFFFFF : 0xFF000000`
  依次为 `ESR | FAR高 | FAR低 | ELR高 | ELR低 | SPSR`，之后死循环。
- **条码照片必须用 `tools/probes/decode60.py <照片路径>` 解码**（需要 numpy/cv2/PIL；之前跑在云主机 vm 上）：绿色掩码找 7 个绿游程 → 5 条分隔线直线拟合 → 顶/底/左/右边界拟合 → 14 个交点解 `cv2.findHomography` → 每条带中心线上的白/黑跳变吸附到最近预测列边界（12+32k）→ 分段线性采样 32 bit。
  旧的「线性 x 映射」会解出垃圾值（0x41ac6f40 之类），**已弃用**。v60 照片里 band1 两次都读到噪声（0xfd65d000），判定噪声后以另一张为准。

---

## 4. 已确认的事实（可以放心当地基）

### 4.1 关键地址（LVA；runtime = LVA + 0x7d500000）

| 符号 | LVA | runtime |
|---|---|---|
| `primary_entry` | 0x4d190f0 | 0x822190f0 |
| `init_kernel_el` / `__cpu_setup` | 0x4d1915c / 0x4d19a44 | |
| `__enable_mmu` | 0x4d195dc | |
| `__primary_switch` | 0x4d19690 | |
| `idmap_cpu_replace_ttbr1` | 0x4d196dc | |
| `__pi_early_map_kernel` | 0x4d26094 | |
| `__pi_map_segment(.constprop)` | 0x4d26050 | |
| `__pi_map_range` | 0x4d26510 | |
| ├ `ldr x4,[x19]`（fault 点） | 0x4d265d4 | |
| ├ 递归调用 `bl` | 0x4d26650 | |
| └ leaf/块描述符写入 `str x4,[x19]` | 0x4d266b8 | |
| `__pi_create_init_idmap` | 0x4d266c0 | |
| `__pi_init_feature_override` | 0x4d25f28 | |
| `__pi_kaslr_early_init` | 0x4d28220 | |
| `__pi_fdt_path_offset` | 0x4d2794c | |
| `relocate_kernel` | 0x4d28168 | |
| `_text / _stext / _etext` | 0x2b80000 / 0x2b90000 / 0x3e40000 | 0x80080000 / 0x80090000 / 0x81340000 |
| `__initdata_begin` = `__pi_init_idmap_pg_dir` | 0x4e40000 | 0x82340000 |
| `__pi_ptes.2`（6 页，0x6000） | 0x4e4a000 | 0x8234a000 |
| `__bss_start` | 0x5636000 | 0x82b36000 |
| `__pi_init_pg_end` | 0x56fb000 | 0x82bfb000 |
| `early_init_stack`（栈顶） | 0x56fc000 | 0x82bfc000 |
| `init_pg_dir`（LVA 0x56ed000） | | 0x82bed000 |
| `_end` | 0x5700000 | 0x82c00000 |

### 4.2 启动顺序（按反汇编逐条核对过）

1. `primary_entry`：`record_mmu_state` → `preserve_boot_args` → `sp = early_init_stack(0x82bfc000)` → `bl __pi_create_init_idmap(x0=0x82340000, x1=0)` → `cbnz x19`（x19==0 时走：`dcache_inval_poc(pg_dir=0x82340000, ptep)`）→ `init_kernel_el` → `__cpu_setup` → `__primary_switch`
2. `__primary_switch`：`bl __enable_mmu(TTBR0=0x82340000 (__pi_init_idmap_pg_dir), TTBR1=reserved_pg_dir)` → `sp=0x82bfc000` → `bl __pi_early_map_kernel(x0=x20, x1=x21=FDT)`
   ⚠️ **`__enable_mmu` 先于 `__pi_early_map_kernel` 执行 —— 所以从 `early_map_kernel` 起 MMU 是开的**（TTBR0 恒等映射，根表 0x82340000）。
3. `__pi_early_map_kernel`（0x4d26094 起，无分支直落到 0x4d26140）：
   - `x2 = x1 + 2MB`（`_text(0x2b80000) <= fdt` → 跳过 `min`，所以 `end = FDT+2MB`）
   - `x0 = &ptep = sp+0x88`，初值 `ptep = __pi_ptes.2 = 0x8234a000`
   - `x3 = pa = FDT`；`w5 = level = 0`；`x6 = tbl = 0x82340000`；`w7 = 0`；`[sp] = va_offset = 0`
   - `x4 = prot`（`0x400 | 0xe8<<48 | (bit0 of [0x50a9000+0xd70] ? 3 : 0x803) | (TCR.DS ? 0x300 : 0)`）
   - **`bl __pi_map_range @0x4d26140`**  ← 死亡点在这一步之内
   - 之后：`dsb ishst` → `memset(0x82b36000, 0, 0xc5000)` → `__pi_fdt_path_offset` → `__pi_init_feature_override` → `__pi_kaslr_early_init` → … → `create_init_idmap #2`(0x4d266c0) → `map_segment×6`(0x4d26050) → `idmap_cpu_replace_ttbr1` → `relocate_kernel` → `br __primary_switched`
4. `__pi_create_init_idmap`：两次 map_range（level=0, va_offset=0, x6=0x82340000）：
   - call1：start=0x80090000(_stext) → end=0x82340000，pa=0x80090000，prot=x9
   - call2：start=0x82340000 → end=0x82c00000(_end)，pa=0x82340000，prot=x9
   - 初始 ptep = pg_dir+0x1000 = 0x82341000，返回时 ptep 放在 x0。
5. `__pi_map_range` 的算法（按 0x4d26510 反汇编）：
   - 循环体：`next = min( (start | lmask)+1 , round_up(end))`
   - `level<=1` → 必下钻（0x4d265d4 `ldr x4,[x19]`）
   - `level==2` → 若 `(start|next|pa) & 0x1fffff == 0` 走 2MB 块（leaf 写）；否则也下钻（到 level3）
   - 下钻分支：`desc = *x19`；若 0 → 从 `*ptep` 分配新表页：`desc = (*ptep & ~0xfff…) | 0x1000_0000_0000_0003`，`*ptep += 0x1000`，`child = ((desc<<42)&0xc000000000000) | (desc & 0x3fffffffff000) + va_offset`；然后 `bl` 递归（level+1）
   - leaf 写路径（0x4d26694，level2 块 & level3 页共用）：`protval = prot|(level==2?1:3)` 加 CONT 逻辑后 `str x4,[x19]` → `x19 += 8`，`start = next`，`pa += next - start`，继续循环
   - 也就是说：**`ldr x4,[x19]`（0x4d265d4）只在 level 0/1、以及 level 2 非 2MB 对齐时执行；level 3 走的是 leaf 写路径，不经过该指令。**

### 4.3 模拟结果（`tools/probes/analysis/{sim.py,run2.py}`）

按 v60 实测参数（FDT=0x8545d000，end=0x8565d000，pa=FDT，level=0，tbl=0x82340000，va_offset=0）：

- create_init_idmap 之后：L0@0x82340000（[0]→L1@0x82341000 的 desc `0x1000000082341003`）；L1[2]=`0x1000000082342003`→L2@0x82342000；L2 共 22 个非零项：`[0]`→L3@0x82343000（368 页 idx144..511 = 0x80090000..0x801fffff）、`[1..16]` 2MB 块 0x80200000…、`[17]`→L3@0x82344000（512 页 0x82200000..0x823fe000）、`[18..21]` 2MB 块 0x82400000..0x82bfffff；池水位 0x82345000。
- `map_fdt`：L2[42]@0x82342150 == 0 → 分配 L3@0x8234a000，填 419 页（idx93..511 → 0x8545d000..0x855fffff）；L2[43]@0x82342158 == 0 → 分配 L3@0x8234b000，填 93 页（idx0..92 → 0x85600000..0x8565cfff）；结束水位 0x8234c000；**全程无 fault**。
- `Image-toff7` 里 **0x82340000–0x82350000 区间（runtime 地址对应文件偏移 0x21A0000 起）全是 0**（如果 bootloader 原样拷贝整个 Image，这些页表内存初始为 0）。

### 4.4 v58–v62 观测记录（要点）

- **v58**：`ve`(vbar+绿) + L1(0x4d26140 map_range 返回后涂青) + L2..C（后续函数返回后涂黄/洋红/橙/紫/蓝，'ca' 型『先 bl 目标再涂色』）。结果：**绿底 + 6 行条码**（三张照片解码一致）：
  - **ESR = 0x96000005**（EC=0x25 同 EL 数据中止、读、DFSC=5 = translation fault, level 1）
  - **FAR = 0x00000001_04f3cf90**
  - **ELR = 0x822265d4**（runtime → LVA 0x4d265d4 = `__pi_map_range` 的 `ldr x4,[x19]`）
  - **SPSR = 0x600003c5**
  - 底色是绿（不是 L1 的青色）→ 异常发生在 L1 那次 `bl map_range` 返回之前（即 map_fdt 的调用内）。
  - 照片：https://aka.doubaocdn.com/s/tt3QJL4XSz ，https://aka.doubaocdn.com/s/uJrmXQ4PI7 ，https://aka.doubaocdn.com/s/MwDBUAwH9b
- **v59**：向量表改 trampoline → C `handler_c` 画 12 行（x0..x30 等）。结果「全屏绿、无条码」→ handler 没画出，原因未查（v60 绕开）。
- **v60**：静默 handler + `paintvals(a..f)`；只有 `ve`(VBAR+绿) 和 P1（0x4d26140 处**先画 6 个入参再执行原 bl**）。照片解码：
  **x1=0x8545d000, x2=0x8565d000, x6=0x82340000, x0=0x82bfbff8, x21=0x82340000, x3=0x8545d000**。
  自洽性检查全部通过（x2=x1+2MB；x6=x21；x0=sp+0x88 且 sp=0x82bfbf70 → 栈顶 0x82bfc000；x3=x1）。
  照片：https://aka.doubaocdn.com/s/AWDiUj1pyy ，https://aka.doubaocdn.com/s/3ioqBVVTQb
- **v61**：新增 B 站点（0x4d265d4 `ldr x4,[x19]` 前先画 `x19,x6,x20,x21,*ptep,x30` 再重放 ldr，红底）+ C 站点（0x4d26144 返回后画页表内容，黄）。
  结果：**无限重启，屏幕快速闪一下「线条很小的黑白格」**。已定位原因（见 §3 警告）：`paintvals` 无条件把 SCTLR.M 置 1，而 B 站点在 `create_init_idmap` 阶段就会命中（那会儿 MMU 关、VBAR 还没装），于是跑飞复位。另外 C 站点漏重放原指令 `dsb ishst`。
- **v62**：`paint2.c` 精确恢复 SCTLR + C 站点补 `dsb ishst`，其余同 v61。用户反馈**「还是黑白格」**（疑似仍是闪屏/重启循环，未最终确认）。

---

## 5. 核心未解矛盾（最值得接着查的地方）

**v58 实测 vs 模拟**：

- 按 v60 实测参数模拟 map_range(map_fdt) 没有 fault；但 v58 实打实记录了 fault。
- FAR = `0x1_04f3cf90`。若假设 VM 是 TTBR0 恒等映射（根表 0x82340000 里只有 L1[2] 一个有效项），`0x104f3cf90 >> 30 & 0x1ff = 4` → L1[4] 为空 → **translation fault level 1**，和 ESR 的 DFSC=5 完全吻合。所以 FAR 本身自洽。
- 问题在于：`ldr x4,[x19]` 只会出现在 level 0/1/2（见 §4.2 第 5 条），按 start=0x8545d000 推算的 x19 只可能是
  `0x82340000`（L0[0]）、`0x82341010`（L1[2]）、`0x82342150`（L2[42]）、`0x82342158`（L2[43]）。
  而 `0x104f3cf90` 低 12 位 0xf90 → idx 0x1f2=498，意味着当时的 **tbl 基址是 0x104f3c000**（第 4 级索引 498 也对不上 start=0x8545d000 的 idx3=93）。
  几个莫名的巧合：`0x104f3cf90 − 0x82340000 = 0x82BFCF90`（正好在 early_init_stack 顶 `0x82BFC000` 上方 0xF90）；`0x104f3cf90 − 0x8545d000 = 0x7FAE1F90`。
- 可能方向（**都未验证**）：
  1. 页表内存初始并非全 0（bootloader 没有整份拷贝 Image / 残留垃圾）→ `desc==0` 判定失效，沿垃圾指针下钻到奇怪 tbl；
  2. 某个假设不成立（例如 v60 的寄存器读数是另一个时刻的；或 v58 的异常现场被污染）；
  3. 其它还没想到的原因。
- 另外注意：**v60 的屏幕（绿底 6 行 = P1 预画）无法区分「map_range fault 了但被静默 handler 吞掉」和「根本没 fault」**——因为 P1 是先画后调。需要新的、明确能分辨的观测。

---

## 6. 下一步建议（给接手的人）

1. **先弄清 v62 现在的真实状态**：拍/录一段屏幕（v61/v62 的「黑白格瞬时闪过」说明 B 站点在 create_init_idmap 阶段就画了条码，之后很快出事）。若 v62 仍在重启循环，说明 ① B 站点在早期阶段还存在别的坑（例如 stub 在 VBAR 未装的阶段触发了异常 → 跳去垃圾 VBAR → 复位；或读 `*ptep` 之类）；或 ② 重启用别的原因。**建议把 B 站点的涂色加一个开关：ve 站点（装好 VBAR 之后）往 blob 区某个字写 1；B stub 先读这个字，==0 就什么都不画直接走原路径**——这样能保证 create_init_idmap 阶段完全不受探针影响。
2. 修好后重跑 v61/v62 的 B+C 方案：B 站点的 6 个值（x19, x6, x20, x21, *ptep, x30）会直接告诉你 `map_range` 实际走的是哪条路径、x19 到底是多少；如果屏幕停在红色说明就死在这个 ldr（x19 就是现场）；如果走到黄色说明返回了，同时 C 站点给出的页表内容（`L2[42]`, `L2[43]`, `*0x8234a2e8`, `*0x8234a000`, `*0x8234b000`, `*0x8234c000`）能验证表是否如模拟所建。
3. 如果矛盾仍在，考虑「**换观测手段**」：不依赖异常，而在 map_range 内部各层级的入口直接把 x19/x6 等画出来（注意每次循环都会重画，最终屏幕 = 最后一次迭代，也要注意别在 create_init_idmap 阶段多画）。
4. 若不想继续深究这个矛盾：也可以回退到 v60 的状态（v60 镜像是最后一个「稳定不重启」的版本，v60 源码在 `tools/probes/v60/`，重打即可），换个方向。

---

## 7. 文件地图

**仓库（`git@github.com:tangshui9527/meizu16sp-mainline.git`，main）**
- `docs/BRINGUP_PROBE_LOG.md` — v23–v62 探针逐版记录
- `docs/HANDOFF.md` — 本文件
- `tools/probes/gen_probe49..56.py` + `probe49..56.S` — v49–v56 涂色探针生成脚本
- `tools/probes/v57/` — `gen_probe57.py`、`gen_probe58.py`、`probe57.S`、`probe58.S`、`handler.c`（6 行条码）、`vec.S`（16×`b handler`）、`link.ld`
- `tools/probes/v59/` — trampoline 版 `vec.S`、`handler.c`（handler_c）
- `tools/probes/v60/` — `gen_probe60.py`、`probe60.S`、`paint.c`（paintvals 旧版：`s|1` 开 M ⚠️）、`vec.S`、`link.ld`
- `tools/probes/v61/` — `gen_probe61.py`、`probe61.S`（B+C 站点）、`paint2.c`（精确恢复 SCTLR）
- `tools/probes/v62/` — `gen_probe62.py`、`probe62.S`（= v61 修正版）
- `tools/probes/decode60.py` — 条码照片解码器（用法 `python3 decode60.py 照片`）
- `tools/probes/analysis/` — `sim.py` / `run2.py`（按反汇编写的 map_range/create_init_idmap 模拟器，注意 `run2.py` 里 `spec_from_file_location('sim','/tmp/mrsim/sim.py')` 路径写死为 /tmp/mrsim）、`map_range.c`（上游 map_range 源码摘录）、`mk_up.c`（上游 map_fdt / early_map_kernel 摘录）、`cmdline_v10.txt`
- `tools/mk-meizu-bootimg.py` — 打包脚本

**Mac mini 的 /tmp（临时，可能被清；重要源码上面已入库）**
- `/tmp/rescue-variants/`：`Image-toff7`（基准 Image）、`dtb7_sym_mem_mp.dtb`、`cmdline_v10.txt`、`v57..v62/`（各版源码 + Image-probeNN + vNN-probeNN.img）
- `/tmp/ir13.cpio.gz`（rescue initramfs）、`/tmp/dtbo_t2.img`（改过的 dtbo）、`/tmp/misc_bootrecovery.img`
- `/tmp/text_dis2.txt`（反汇编，含 0x4d26094 起 early_map_kernel 与 0x4d26510 起 map_range）、`/tmp/nm_all.txt`（符号表）
- `/tmp/mrsim/`（sim.py、run2.py）

**云主机 vm 的 /tmp**
- `/tmp/decode60.py`（已同步进仓库）；条码照片在 vm 的会话附件里（URL 见 §4.4）

**原厂备份**：`/Users/tangshui/Desktop/hui-boot-backup-20261218/`（见 §1）

---

## 8. 其它坑 & 注意事项

- 用户偏好：① 每次回答先把用户的问题翻译成地道英语（B1 水平，可中英夹杂、难词括号注中文）；② 叫用户回 fastboot 前先 `fastboot devices` 确认；③ 别用相近颜色（青/蓝易混）；④ 用户只报「最终稳态屏幕颜色」+ 照片；⑤ 用户对反复失败不满，要求先动脑；⑥ 别在磁盘留超大临时文件（之前爆过 `No space left on device`）。
- 关键改动前先备份/可回滚：misc 分区被改成了「引导进 recovery」（`/tmp/misc_bootrecovery.img`），回 Android 必须刷回原厂 misc + dtbo。
- `__pi_map_range` 的 `ldr x4,[x19]` 对应 ESR 的 DFSC=5（level 1）——是「1 级页表项无效」而不是「fault 发生在 level 1 的 ldr」的别称，注意别混淆。
- 引脚：v59 的 trampoline handler 没出条码原因没查；v60 照片的 band1 有单 bit 噪声（v58 照片 #2 ESR 首位也有噪声 0x16000005→0x96000005，靠多张照片交叉验证）。