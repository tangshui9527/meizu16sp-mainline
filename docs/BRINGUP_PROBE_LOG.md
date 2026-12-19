# 早期启动颜色探针记录（2026-12-19）

目标：让 Meizu 16s Pro（m1973 / SM8150-AC）真机启动主线 Linux v7.3.7 rescue initramfs。
现象：内核在 `__pi_early_map_kernel` 早期映射阶段停住，屏幕/串口无任何输出。

## 方法

- 基准镜像：CI 产出的 7.3.7 `Image`（44,784,128 字节）。
- 地址换算：符号 LVA − `BASE(0x2b80000)` = 文件偏移。
- 探针 blob 放在空闲区 `HOLE2_FO=0x84eca0`（VA `0x33ceca0`，2560 B）。
- 站点用 `B` 跳到探针；探针先关 MMU（`SCTLR_EL1.M=0`），用物理地址
  向帧缓冲 `0x9c000000 .. 0x9c932a00`（1080×2232×4 ≈ 9.65 MB）写纯色，
  再恢复 SCTLR 与 NZCV，跳回原处继续执行。
- 像素字 ABGR：`0xFF000000 | B<<16 | G<<8 | R`。
  红 `0xFF0000FF`、绿 `0xFF00FF00`、黄 `0xFF00FFFF`、青 `0xFFFFFF00`、
  蓝 `0xFFFF0000`、洋红 `0xFFFF00FF`、白 `0xFFFFFFFF`、橙 `0xFF0080FF`。

## 关键地址（LVA，base=0x2b80000）

| 符号 | 地址 |
|---|---|
| `__pi_map_segment.constprop.0` | 0x4d26050 |
| `__pi_early_map_kernel` | 0x4d26094 |
| `__pi_map_range` | 0x4d26510 |
| `__enable_mmu` | 0x4d195dc |
| `__primary_switch` | 0x4d19690 |
| `idmap_cpu_replace_ttbr1` | 0x4d196dc |
| `__pi_relocate_kernel` | 0x4d28168 |
| `_text / _stext / _etext` | 0x2b80000 / 0x2b90000 / 0x3e40000 |
| `inittext` 段 | 0x4d20000..0x4e40000 |
| `__pi_init_pg_dir` | 0x56ed000 |
| `early_init_stack` | 0x56fc000 |
| `_end` | 0x5700000 |

`__pi_early_map_kernel` 后半段（0x4d26448 起）：

1. **A** 0x4d26448  `bl idmap_cpu_replace_ttbr1`（x26=0x56ed000）
2. **C** 0x4d26450  `bl __pi_relocate_kernel`
3. **D** 0x4d26470  `bl map_segment` — unmap text `[_stext,_etext)`
4. 0x4d26474..0x4d26480  `dsb ishst; isb; tlbi vmalle1; isb`
5. **E** 0x4d264a0  `bl map_segment` — remap text（text_prot, may_use_cont=1）
6. 0x4d264a4  `ldr x3,[sp,#0x78]`（=0x4e40000，F 的 end 参数）
7. **F** 0x4d264c4  `bl map_segment` — map inittext `[0x4d20000,0x4e40000)` 为 text_prot
8. 0x4d264d8  `bl memmove`（init_pg_dir → swapper_pg_dir）
9. **G** 0x4d264e4  `bl idmap_cpu_replace_ttbr1`（swapper_pg_dir）
10. 恢复寄存器 → `ret` → `__primary_switch` → `br` `__primary_switched`

## 探针结果（v23 → v52）

| 版本 | 改动要点 | 最终屏幕色 / 结论 |
|---|---|---|
| v23 | ms 探针（`__pi_map_segment` 入口涂绿） | 绿：走到 map_segment |
| v24 | 更多站点涂色 | 紫 |
| v25–v27 | E 返回后涂蓝 | 蓝（死在 E 之后） |
| v28–v43 | 排除看门狗 / MMU 恢复 / CONTIG / nzcv / 异常向量 等 | 均停在 D 的涂色，未能定位具体指令 |
| v44 | D 青；E 用 trampoline 调（涂蓝后继续） | “直接就是蓝色”：E 能返回，之后死 |
| v45 | 同 v44 且 NOP F | 仍死在 F 前 → 排除 F |
| v46–v47 | E 探针去掉 / E 恢复原版 | 仍死 → E 的探针本身不是凶手 |
| v48 | E 返回后 0x4d264a4/0x4d264b8/0x4d264c8 放探针（紫/橙/白） | 只有 D 色 → P1(0x4d264a4) 没触发 |
| v49 | 探针挪到 0x4d264a8（白）/0x4d264b8（橙）/0x4d264c8（紫） | 仍是 D 色 → 0x4d264a4 的 `ldr x3,[sp,#0x78]` 过不去 |
| v50 | 换调色板（D=洋红）；NOP 掉 E；探针 a8 白、b8 橙 | 用户报“绿→蓝”（洋红被叫蓝）；白/橙未出现 → 即使 NOP E 也死 |
| v51 | 撤掉 A/C 探针（原版 bl 直调）；D=纯红；0x4d264a4 改 `movz x3,#0x4e4,lsl16` | 停在**绿**：比 v50 死得更早 → 撤探针后有变化 |
| v52 | A/C 探针加回（洋红/黄）+ D 红 + 0x4d264a4 改 `movz x3` | 已构建，待刷 |

## 探针结果（v53 → v62）

| 版本 | 改动要点 | 最终屏幕 / 结论 |
|---|---|---|
| v53–v56 | 继续涂色探针：在 `map_range` 入口/表项检查处加“条件探针”（仅当 x0==0 时涂色，验证 ptep 游标为空假说）；补 relocate 内部 c1/c2/c3 站点；仍 NOP 掉 E | 未得到能定义死亡点的颜色变化；脚本见 `tools/probes/gen_probe53..56.py` |
| v57 | 引入**异常向量表**：`ve` 站点（`__pi_early_map_kernel` 入口，0x4d26094）装 `VBAR_EL1` 并涂绿；`handler()` 读 ESR/FAR/ELR/SPSR 后画 6 行条码；另加 C/s1/s2/D/E/F/G/late 涂色点 | 全屏绿色、无条码（没有记录到异常） |
| v58 | 站点改为 `ve`(绿)+`L1`(青,0x4d26140 map_range#1 返回)+`L2..C`（init_feature_override/kaslr/idmap#2/map_segment×6/relocate 返回的 'ca' 探针） | **绿底 + 6 行条码**（拍到 3 张一致照片）→ 异常发生在 L1 的 map_range 返回之前 |
| v59 | 向量表改为 16×`b handler` + 汇编 trampoline 保存 x0..x30 调 C 版 handler_c（画 12 行） | 全屏绿色无条码（handler 没画出；原因未查，v60 绕开） |
| v60 | 静默 handler（死循环）+ `paintvals(a..f)`（C 版：关 MMU→画 6 行条码→按原值恢复 SCTLR）；只有 2 个站点：`ve`(VBAR+绿) 与 P1（0x4d26140，**先画 6 个参数再执行原 bl**） | 绿底 + 6 行条码。解码得参数：x1=FDT=0x8545d000, x2=end=0x8565d000, x6=tbl=0x82340000, x0=&ptep=0x82bfbff8, x21=0x82340000, x3=pa=0x8545d000 |
| v61 | 新增 B 站点（0x4d265d4 `ldr x4,[x19]` 前先画 x19/x6/x20/x21/*ptep/x30，再重放 ldr）与 C 站点（0x4d26144 返回后画页表内容，黄） | **无限重启**，屏幕快速闪一下“线条很小的黑白格” → 诊断：`paintvals` 恢复 SCTLR 时无条件置 M=1，而 B 站点在 `create_init_idmap` 阶段（MMU 本来是关的）也会被命中 → MMU 被强行打开、跑飞 → 复位；旁边 C 站点还漏了原指令 `dsb ishst` |
| v62 | 修 `paintvals` 为精确恢复原 SCTLR（`paint2.c`），C 站点补回 `dsb ishst` | 用户报“还是黑白格”（仍似重启循环）→ **v62 的修复是否生效/重启原因未确认** |

### v58 异常现场（三张照片解码一致）

- ESR=0x96000005（EC=0x25 同 EL 数据中止，DFSC=5 = **translation fault, level 1**，读）
- FAR=0x00000001_04f3cf90
- ELR=0x822265d4（runtime）= LVA 0x4d265d4 = `__pi_map_range` 里的 `ldr x4,[x19]`
- SPSR=0x600003c5；屏幕底色绿（未到 L1 的青色 → 死在 L1 调 map_range 内部）
- **注意**：`__enable_mmu` 在 `__primary_switch` 里先于 `__pi_early_map_kernel` 被调用 → map_range 运行时 **MMU 是开的**（TTBR0=__pi_init_idmap_pg_dir=0x82340000），所以才会出现 translation fault。

### v60 解码出的参数与模拟结论（矛盾点）

- 按 v60 实测参数（FDT=0x8545d000, end=+2MB, pa=FDT, level=0, tbl=0x82340000）逐指令模拟
  `__pi_create_init_idmap` + `map_range(map_fdt)`：全程**无 fault**（L0→L1[2]→L2[42] 分配 L3@0x8234a000 填 idx93..511；
  L2[43] 分配 L3@0x8234b000 填 93 页；水位 0x82345000→0x8234c000；6 页池只用 2 页）。
- 但 v58 实测 FAR=0x1_04f3cf90（其 L1 索引=4，符合 ESR DFSC=5；低 12 位 0xf90 → idx 498）与模拟矛盾，**未解**。

## 当前状态（2026-12-19 晚）

- 手机里当前运行的是 **v62**（用户反馈仍是快速闪过的黑白格；疑似仍在重启循环，待确认）。
- 详细的交接说明（已确认事实、未决矛盾、文件地图、下一步建议、刷机/回安卓流程）见 **`docs/HANDOFF.md`**。

## 复现

`tools/probes/gen_probe5x.py`（需与 `Image-toff7` 基准镜像同目录，工具链
`/opt/homebrew/opt/llvm/bin/clang|ld.lld|llvm-objcopy|llvm-nm`）；
v57 起各版本源码在 `tools/probes/v57..v62/`；v58+ 照片条码解码器：`tools/probes/decode60.py`；
打包用 `tools/mk-meizu-bootimg.py --image Image-probeNN --dtb … --ramdisk … --cmdline …`。