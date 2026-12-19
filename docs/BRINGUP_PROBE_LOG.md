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

## 当前判断与下一步

- 死亡点集中在执行完 D（unmap text）+ `tlbi vmalle1` 之后、回到 0x4d264a4 附近。
- v50 证明即使跳过 E 调用也到不了 0x4d264a8 → 与 E 无关。
- v51 停在绿 → A/C 两处探针 trampoline 被撤掉后流程死得更早（待 v52 验证）。
- v52 待刷卡：手机需进入 fastboot（`fastboot devices` 确认序列号后）：
  ```
  fastboot flash dtbo /tmp/dtbo_t2.img
  fastboot flash recovery v52-probe52.img
  fastboot flash misc /tmp/misc_bootrecovery.img
  fastboot reboot
  ```
- 回安卓：刷回桌面备份 `/Users/tangshui/Desktop/hui-boot-backup-20261218/` 中的原厂 dtbo.img + misc.img。

## 复现

`tools/probes/gen_probe5x.py`（需与 `Image-toff7` 基准镜像同目录，工具链
`/opt/homebrew/opt/llvm/bin/clang|ld.lld|llvm-objcopy|llvm-nm`）；
打包用 `tools/mk-meizu-bootimg.py --image Image-probeNN --dtb … --ramdisk … --cmdline …`。