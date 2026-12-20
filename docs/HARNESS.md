# pstore 盲传实验框架：原理、搭建与用法

> 实现在 `tools/harness/`；所有实测结论在 `docs/FINDINGS.md`。
> 框架的目标：**没有串口、没有可用屏幕**时，测出主线内核在哪条指令、为什么死。办法是让原厂内核当"宿主"——从 boot 分区进入、把现场写进 ramoops、原厂内核照常启动进 SHRP（带 adb root 的 recovery），adb 取记录。

---

## 1. 原理

### 1.1 镜像结构

`build.py` 拼出来的 `boot.img`：

```
UNCOMPRESSED_IMG + len
+ kernel_area:
    内核镜像（待测内核；第一条指令被替换成 `b` 跳到洞穴，洞穴代码嵌在镜像内）
    零填充
    LZ4 压缩的原厂内核 blob（"M16SLZ4B LOB00001" 魔数 + 长度 + 校验）
    [主线设备树（--host mainline 时）]
+ 原厂 dtb tail
+ SHRP 的 ramdisk（带 adb root 的恢复环境）
```

镜像加载到物理地址 `0x80080000`；原厂内核入口 `0x81c00000`（T0 实测）。

### 1.2 两个执行阶段

- **洞穴（`cave.S`，在镜像内，MMU 开关都能执行）**
  - `stage0`（入口钩子）：`dc civac` sweep 镜像自身范围（**千万不要扫到保留区，会卡死**）→ `ic iallu` → 把交接现场存到 `BOOT_PA=0x9f87f000` → 装自己的异常向量 → 把 stage 2 拷到 `ST2_PA=0x9f840000` → 切栈 → 调 stage 2。
  - 另有主线钩子 `H1/H3/H4`、`st2_resume`、`fallback_entry`、`vec_common`、`st2_install`、异常向量（固定偏移布局见 `cave.S` 注释与 `build.py` 的 `CAVE_SYMS`）。
- **stage 2（`st2_entry.S` + `st2.c` + `lz4.c`，运行在 ramoops 区 `0x9f840000`）**
  - 写 TLV 记录（STATE / MEM / FAULT / LOG / SUM / HANDOFF / FOUND）、校验和、内存快照、找 blob、LZ4 解压、`st2_handoff` 交接原厂内核。
  - 结束方式：
    - `resume`：原样恢复寄存器/系统寄存器，跳回 `ENTRY_RET=0x81c00000`（T1b 验证⚠️——sweep 必须只扫镜像自身）。
    - `handoff`：把 LZ4 blob 原地解压覆盖回 `0x80080000` 再以 bootloader 的状态跳进去（H1/H2 卡死，未打通）。
    - `mainline --stop N`：把主线内核交给它跑，`stop 2` 在 `__primary_switched` 处故意制造一次 fault 并记录下来（T4，未上板）。
- **容错探针 T2（`probe2.S`）**
  - 放在原厂内核首页填充区（`0x80080000..0x80080800`，不碰内核代码，省掉 LZ4 blob）。
  - 自带向量表（`VBAR = 0x80080000`，同步异常入口 `+0x200`），每步前后写事件（32 字节/条，从记录偏移 `0x200` 开始）；出异常就记下 ESR/FAR/ELR 并 `ELR+=4` 跳过。
  - `TRY_PA=0x9f87e000` 有"尝试计数"：中途复位的话下次开机直接回原厂内核，不会无限重启。
  - `--steps` 掩码选做哪几组：bit0 `ic iallu`、bit1 `tlbi vmalle1`、bit2 读 `ADDR_TABLE` 的 12 个地址、bit3 对它们 `dc civac`、bit4 全范围 sweep、bit5 ramoops 内写/执行/切栈/拷贝、bit6 放开 `DAIF.A`。
  - 实测结论见 `docs/FINDINGS.md` §7.2–7.3：**读/dc 保留区会卡死（M2），其余都安全（M0/M1/M4）**。

### 1.3 数据怎么回来

- ramoops 区 `0x9f800000`：记录区 + console 区各 512 KiB（和原厂设备树一致）。
- 记录格式：记录区头 12 字节 `{sig=0x43474244, start, size}`，签名最后写；`pstore` 导出的 `console-ramoops-0` 不含这 12 字节（`decode_rec.py` / `run.py` 自动补假头）。
- `run.py` 流程：`fastboot flash boot <img>` + `flash misc misc_blank` → 重启 → 等 ~10–12 秒手机自己回到 SHRP adb → 校验分区 → `adb pull /sys/fs/pstore/console-ramoops-0` → 解码。
- ⚠️ **自动回 SHRP 有前提**：探针必须能正常结束。如果探针把手机卡死在魅族 LOGO（T1、T2 全量、M2、H1、H2 都发生过），不会自己回来，必须人工长按电源 ~10 s → 电源+音量下进 fastboot 重刷；`probe2.S` 的异常向量只能跳过可恢复的同步异常，挡不住直接把 SoC 卡死的操作。

---

## 2. 重新搭起来

`build.py` 里的路径目前写死为 `/tmp` 下的约定位置（见文件顶部常量），需要准备：

| 路径 | 内容 | 从哪来 |
|---|---|---|
| `/tmp/m16sp-build/parts/stock_kernel.bin` | 原厂内核 `Image`（37,152,780 B，未压缩） | 原厂 `boot.img`（魅族 `UNCOMPRESSED_IMG` 头之后） |
| `parts/shrp_header.bin` / `shrp_ramdisk.bin` / `shrp_dtb_tail.bin` | SHRP / TWRP recovery 的分段 | `16Sp SHRP2.3.2一键刷入工具` 里的 `recovery-TWRP-3.3.1-1106-MEIZU16S-CN-wzsx150.img`（SHA-256 `9aa664f4…`，64 MiB，TWRP 3.4.0-0，带 adb root）拆出：header 4 KiB、ramdisk、末尾两个 FDT |
| `/tmp/rescue-variants/Image-toff7` | 主线 v7.3.7 `Image`（text_offset 改成 0x80000 的版本） | 仓库 `.github/workflows/kernel-upstream.yml` 的构建产物，或自行从 v7.3.7 `Image` 改 text_offset |
| `/tmp/rescue-variants/dtb7_sym_mem_mp.dtb` | 主线 m1973 设备树 | 同上构建产物 |

`parts/` 被 `.gitignore` 排除（厂商 ramdisk 不入库）。`--host mainline` 还需要对应的 mainline 镜像与 DTB；`--host stock` 的 T0/T2/T1b 只需要上表四项。

依赖：`/opt/homebrew/opt/llvm/bin/{clang,ld.lld,llvm-objcopy,llvm-objdump,llvm-nm}`、`dtc`、python 包 `lz4`、`tools/harness/pyenv` 里的 Unicorn 2.1.4（`emu.py`）；`adb`/`fastboot` 默认在 `/opt/homebrew/bin/`，序列号用环境变量 `M16SP_SERIAL` 覆盖（默认值是作者的机器，必须改成你的）。

### 常用命令

```bash
cd tools/harness
# 构建（每次构建都会先跑 hosttest 和 Unicorn 仿真）
python3 build.py --host stock --mode probe  --build-id T0
python3 build.py --host stock --mode probe2 --steps 0x63 --build-id M4
python3 build.py --host stock --mode resume --check-handoff --build-id H3
python3 build.py --host mainline --stop 2
# 上板（手机需在 fastboot；会刷 boot、清 misc、重启、等回 SHRP、取记录并解码）
python3 run.py --image out/stock_probe_T0/boot.img --timeout 180
# 单独解码记录
python3 decode_rec.py <record.bin> [--dump <dir>]
```

> 真机操作铁律：每次 `adb` / `fastboot` 都要带 `-s $M16SP_SERIAL`；刷 `boot` 前先确认设备是目标机；`fastboot boot` 在这台机上不可用；刷写前先 `fastboot erase boot` 清掉更大镜像留下的尾巴；`Fetching super … FAILED unknown command` 是无害的。

---

## 3. 文件一览

| 文件 | 作用 |
|---|---|
| `build.py` | 组装 `boot.img`（`--host stock --mode probe/probe2/resume/handoff`；`--host mainline --stop 0/1/2`；`--steps` 掩码；`--check-handoff` 即 H3 的 `st2_check`）；随后自动跑 `hosttest` + `emu.py` |
| `cave.S` | 洞穴：stage0 入口、主线钩子、`st2_resume`、`fallback_entry`、`vec_common`、`st2_install`、异常向量、内嵌 stage 2 |
| `st2.c` / `st2_entry.S` / `st2.ld` | stage 2：记录、校验和、内存快照、找 blob、LZ4 解压、`st2_handoff`（H1/H2 修了系统寄存器）、`st2_check`（H3 计时） |
| `lz4.c` | 无缓存可用的按字节/对齐字拷贝与 LZ4 解码（`-mstrict-align`） |
| `probe.S` | T0 探针（已上板成功） |
| `probe2.S` | T2 容错探针（M0/M1/M4 上板验证） |
| `emu.py` | Unicorn 指令级仿真（只仿真 MMU 关着的路径；含 MMU stub 的 TCR/页表属性设置） |
| `hosttest.c` / `host_glue.h` | 在宿主机上原生执行 stage 2 的 C 代码 |
| `decode_rec.py` | 记录解码（含 T2 事件表） |
| `run.py` | 刷写 → 等手机自己回 SHRP → 校验 → 取记录 → 解码 |
| `home_base.sh` | `verify` / `restore`：确认或恢复"基地"（`boot` 里是 SHRP、`misc` 指向 recovery） |
| `evidence/` | T0 / T2 M0,M1,M4 / T1b 的原始记录与解码文本；全部构建的哈希与结果 `builds_2026-12-19.json` |
| `lz4test.c` `sumtest.c` `tc_test.c` | 拷贝、校验和、记录格式的宿主小测试 |

---

## 4. 状态速查

- **已真机验证**：`--host stock` 的 `probe`(T0)、`probe2`(M0/M1/M4 成功；M2 卡死，确认读保留区致命)、`resume`(sweep 收窄后的 T1b)。`evidence/` 里有对应记录。**注意这些成功都是事后结论，不是自动化保证**——同一套 `run.py` 在卡死的镜像上只会超时，手机得人手动救。
- **未上板**：`handoff`(H1/H2 卡死；H3 `--check-handoff` 已构建仿真通过)、`--host mainline` 全部 stop 级别（T4）。
- 题目之外：`bringup-local/`（本机工作目录，未入库）里曾存 `parts`、`Image-toff7` 等大文件的副本，已被清理/不入库；重新获取见 §2。