# 交接文档 V2 — 换观测手段：pstore 回传的指令级实验框架

> 日期：2026-12-19 深夜。接手顺序：**先读本文件**，再读 `docs/HANDOFF.md`（上一阶段的"屏幕涂色 / 条码"探针，§4–§5 里的 mainline 早期故障线索仍然有效）和 `docs/BRINGUP_PROBE_LOG.md`。
> 本阶段的代码在 `tools/harness/`（文件说明见其中的 `README.md`），分支 `bringup/harness-pstore`。

---

## 0. 一句话现状

用户叫停了"往屏幕涂色 / 拍照解码"的观测方式。我换成了**把现场写进 ramoops 区、由原厂内核的 pstore 带回 SHRP** 的办法：最小探针 T0 已经上板成功，第一次拿到了 bootloader 交接内核时的真实状态（MMU 是关的）；完整的实验框架写好并通过了指令级仿真，但重负载版本（T1）上板**卡死在魅族 LOGO** 一次（用户救回），原因还没定位。下一步是用"自带故障保护"的微型探针逐项排查，然后再去抓 mainline 的真实故障现场。

目标不变：Meizu 16s Pro（`m1973` / SM8150-AC）跑主线 Linux v7.3.7 + Debian 13，做成无头服务器。

---

## 1. 用户的要求（必须照办）

- 接手时原话：「接手这个项目，他做了 60 多次，都没有成功。我感觉你也不一定需要按照他的思路，按照你自己的方法也可以……最好就不要用什么空白格、黑白格之类的，也不要拍照，因为它不好移动。而且你的图像分析法也不是很好，除非你能把这个图像复制到内存中，或者存在哪里自己取，这样就好。麻烦我的事的话，尽量少干」
  → 不要屏幕格 / 黑白条码 / 拍照；数据要自己能取回；**尽量少让用户动手**。手机每卡死一次，用户都得按键救回，所以每个上板的镜像都要先做到"必然能回来"。
- 多机防误操作铁律（原话）：「本机 Mac 上还连着其它开发手机（如 mi6 / 192.168.31.6 / /dev/cu.usbmodem21201 与 r11 / 192.168.31.11 / /dev/cu.usbmodemr11t_arch1）。绝对不要碰 mi6 或 r11 的 IP、串口或工程目录（只可只读参考 /Users/tangshui/test/sagit-mainline-repo）。」
  本机的 hui 序列号是 **`973QAEVP9D3HQ`**；**每一条 adb / fastboot 命令都必须带 `-s`**。另外还连着：`192.168.31.99:1122`（小米 11，product:venus，不是我们的）、`Z91QGEWQ22GTJ`（勿刷）。
- Debian 13 merged-usr：模块包解压到 `/usr/`；禁止用 `/dev/mem` 读写时钟 / MMCC 寄存器；刷 boot 一律刷完做 SHA-256 读回校验；仓库里不放任何密码 / 私钥 / 原厂私有固件。
- 用户问「要不要提交」之前不要自行 commit / push；不要在磁盘上留超大临时文件。

---

## 2. 手机此刻的状态（交班时已核对）

- hui 在 **SHRP**（`adb` 可见，`uname -r` = 4.14.83-perf+，uid 0，TWRP 3.4.0-0，`ro.boot.mode`=recovery）。
- `boot` 分区 = 基地镜像，`/dev/block/by-name/boot` 的 sha256 = `d94766836b2714f498ac01099b7f08a54c13744934bd1e6899fb8e628f76bf2b`（已读回核对）；`misc` = `/tmp/misc_bootrecovery.img`。即"每次开机都进 SHRP"的基地状态。
- 确认 / 恢复基地：`bash /tmp/m16sp-build/home_base.sh verify`，`bash /tmp/m16sp-build/home_base.sh restore`（脚本已实测一遍，约 40 秒）。
- 回 Android 需要：刷回用户自己的原厂 `boot`、`misc`、`dtbo` 备份（位置见旧交接 `docs/HANDOFF.md` §1，`/Users/tangshui/Desktop/hui-boot-backup-20261218/`），本阶段没有动过 `dtbo`。

---

## 3. 材料在哪，重启 Mac 之后怎么恢复

| 东西 | 位置 | 说明 |
|---|---|---|
| 框架源码（权威版本） | 仓库 `tools/harness/` | 入库 |
| 工作目录 | `/tmp/m16sp-build/` | 源码副本 + `parts/`（从 SHRP 镜像里拆出来的内核 / ramdisk / 设备树）+ `out/`（构建产物）+ `pyenv/`（Unicorn 2.1.4） |
| 分析目录 | `/tmp/m16sp-analysis/` | `partdump/hui-boot-full.img`（**基地镜像**，96 MiB）、`dtbs/`（原厂设备树）、`shrp/…`（SHRP 镜像，`build.py` 从这里拆 `parts/`） |
| mainline 变体 | `/tmp/rescue-variants/` | `Image-toff7`（text_offset 改成 0x80000 的 Image）、`dtb7_sym_mem_mp.dtb`、旧探针 |
| `misc` | `/tmp/misc_bootrecovery.img` | |
| **持久副本** | 仓库根目录 `bringup-local/`（659 MB，已被 `.gitignore` 忽略） | 上面四项的完整拷贝，只是去掉了可重新构建的 `boot.img` / `kernel_area.bin` |

`/tmp` 重启后会清空。恢复：

```bash
cd /Users/tangshui/test/meizu16sp-mainline-workspace
cp -R bringup-local/m16sp-build /tmp/ && cp -R bringup-local/m16sp-analysis /tmp/ \
  && cp -R bringup-local/rescue-variants /tmp/ && cp bringup-local/misc_bootrecovery.img /tmp/
rsync -a tools/harness/ /tmp/m16sp-build/        # 以入库源码为准
# Unicorn 环境若失效：python3 -m venv /tmp/m16sp-build/pyenv && /tmp/m16sp-build/pyenv/bin/pip install unicorn==2.1.4
```

工具：`/opt/homebrew/opt/llvm/bin/{clang,ld.lld,llvm-objcopy,llvm-objdump,llvm-nm}`、`dtc`、python `lz4`。QEMU 没装（见 §7 第 5 条）。

---

## 4. 已经确证的事实（可以当地基）

### 4.1 原厂内核（4.14.83）能做什么、不能做什么
- `CONFIG_KEXEC` 未开；`CONFIG_MODULE_SIG_FORCE=y`（不能加载未签名模块）；`CONFIG_DEVMEM` 未开。→ **没有任何"在原厂系统里加载代码"的途径，实验只能通过刷 boot 分区的镜像进行**。
- `CONFIG_PSTORE=y`、`CONFIG_PSTORE_CONSOLE=y`、`CONFIG_PSTORE_RAM=y`，设备树里 `ramoops_region@9f800000` 大小 `0x80000`。原厂内核自己不往这块写（`/proc/consoles` 只有 `ttyMSM0`），所以是干净的"带回数据的信箱"。
- `fastboot boot` 在这台机器上不可用（旧交接提示词里"先临时引导再刷"的做法走不通）。
- 分区：`boot` 96 MiB、`bootbak`、`recovery`（SHRP）、`misc`、`dtbo`。

### 4.2 启动镜像与入口
- 镜像格式：`UNCOMPRESSED_IMG` + u32 长度，ABL 把这 20 字节后面的内容拷到 **`0x80080000`**，设备树必须紧跟在被拷贝的区域之后。
- 原厂内核：37,152,780 字节，第一条指令是 `b +0x1b80000`，真正的入口 **`ENTRY_RET = 0x81c00000`**；首页 `[0x40, 0x800)` 是全零填充 → T0 探针就放在 `0x80080040`。
- mainline `Image-toff7`：text_offset 0x80000，image_size 0x2b80000，`_end = 0x82c00000`；链接地址 = 文件偏移 + 0x2b80000，运行地址 = 链接地址 + 0x7d500000。钩子位置（链接地址）：H0 `primary_entry` 0x4d190f0、H1 0x4d196a0、H3 0x4d196b8、H4 `__primary_switched` 0x4d291dc；洞穴在 0x3e39000（物理地址 0x81339000）。

### 4.3 T0 实测：bootloader 交接内核那一刻（原文在 `tools/harness/evidence/T0_decoded.txt`）

| 项 | 值 | 含义 |
|---|---|---|
| SCTLR_EL1 | `0x00c00808` | **M=0、C=0、I=0**：MMU 关、缓存关，只有对齐检查开着 |
| x0 | `0x8397b000` | 原厂设备树；x1–x3 = 0 |
| SP | `0x9ba2a110`（SPSEL=1） | SP_EL0 = `0x9ff17000` |
| DAIF | `0x3c0` | 中断全屏蔽 |
| VBAR | `0x9fc04000` | ABL 的异常向量 |
| TTBR0 / TTBR1 | `0x9ff23000` / 0 | 残留的页表基址；TCR `0x80803510`，MAIR `0xffbb4400`，CPACR `0x300000` |
| MPIDR | `0x81000000` | 0 号核，在 1 号簇 |
| MIDR | `0x51df805e` | 高通 Kryo 4xx Silver（Cortex-A55 一类），ARMv8.2 |
| CTR_EL0 | `0x8448004` | 指令 / 数据缓存行都是 64 字节 |
| CNTFRQ | `0x124f800` | 计数器 19.2 MHz |
| ID_AA64MMFR0 / 1 | `0x101122` / `0x10212122` | 44 位物理地址，支持 4K / 16K 页 |
| ID_AA64PFR0 / 1 | `0x11112222` / 0 | 没有 BTI、SSBS、MTE 这些新特性 |
| DCZID / CCSIDR / CLIDR | 4 / `0x70ffe07a` / `0xc3000123` | |

→ 用 Unicorn 的新核心模型去仿真 mainline 的真实早期代码**不可信**（CPU 差太多）。

### 4.4 不开 MMU 时的访存代价
8192 次跨缓存行的读（地址每次 +64）用了 51932 个计数周期 ≈ 2.7 ms，**每次约 330 纳秒**；8192 次空循环只用 97 个周期 ≈ 5 微秒（整条缓存行一次取回，紧凑循环几乎不受影响）。
→ 按这个速度，T1 的记录工作只要几秒。**T1 是真的卡死，不是慢。**

### 4.5 数据怎么带回来（T0 已验证）
- ramoops 记录区开头是 12 字节缓冲头 `{sig=0x43474244, start, size}`，后面是数据；**签名最后写**，被打断的探针不会留下"有效"记录。
- pstore 导出的 `console-ramoops-0` **只有数据部分**（不含 12 字节头）；`run.py` 发现拉下来的文件开头不是签名时会自动补一个假头再解码。
- 流程：`run.py` 刷 `boot` + 清空 `misc` → 手机 12 秒左右自己回到 SHRP → 校验分区 → 取记录。全程不需要用户动手。

### 4.6 软件上踩过的坑（都已修，别再犯）
- **SP_EL0 / SP_EL1 正在使用时读写自己是 UNPREDICTABLE**（Unicorn 直接报未定义异常）。只能读"空闲"的那个 bank，要写就先切 SPSEL。
- stage 2 里"移交原厂内核"的代码不能放在洞穴里：解压原厂内核时会把洞穴覆盖掉。现在放在 stage 2 的 `0x9f840800`。
- zsh：变量不会按空格拆词（`fastboot -s $SER …` 要写成函数或脚本）；`$"…"` 是本地化字符串语法；`rm out/*_s0` 没匹配会报错。→ 用 `#!/bin/bash` 的脚本。
- `ld.lld` 里 `nm` 给出的洞穴符号是相对洞穴基址的；宏里的表达式要加括号。
- Unicorn 不能仿真"MMU 打开"的路径，也不走异常向量；异常处理路径目前没有仿真手段。

### 4.7 mainline 设备树的保留内存（已对比，未发现和早期故障有关的差异）
`dtb7_sym_mem_mp.dtb` 基本照搬了原厂的保留区。不同之处：原厂 `0x85e00000+0x140000`（xbl_aop_mem），mainline 写的是 `0x85d00000+0x140000`；原厂 `0x86200000+0x5500000`，mainline 拆成 `0x86200000+0x3900000` + `0x89b00000+0x200000` + `0x89d00000+0x1a00000`；mainline 另有 cmd-db、rmtfs-mem、simple-framebuffer、`ramoops@9f800000`。内存 bank 两边一致（`0x80000000+0x3bb00000`、`0xc0000000+0xc0000000`、`0x1_80000000+0x1_00000000`）。
`0x85e40000..0x85f00000` 这一段 mainline 没保留而原厂保留了，以后跑起来可能要补，但和"最早的故障"无关。

---

## 5. 两次卡死，以及还没解开的谜

### 5.1 第一次（旧设计，修掉了）
stage 0 在 SPSEL=1 时读了 SP_EL1（见 4.6），由仿真抓到并修正。

### 5.2 第二次：T1（`stock_resume_s0`，sha256 `54ffaf41025f0853`）卡在魅族 LOGO，**原因未明**
仿真和 hosttest 都通过。T1 在真机上比 T0 多做了这些事，按先后顺序：
1. `dc civac` 把 `[0x80080000, 0x86000000)` 和 ramoops 区整段清理一遍 —— **这一步在切换到我们自己的异常向量之前**，而且范围里包含 `hyp_mem@85700000`、`xbl_aop_mem@85e00000` 这些受保护的区域。
2. `ic iallu`。
3. 往 `0x9f87f000` 写"引导块"，装我们自己的 VBAR，把 stage 2 拷到 `0x9f840000` 并在那里执行，栈也放在 `0x9f87f000`。
4. C 代码 `pristine()`：清记录区（约 16K 次写）、对镜像做校验和（约 700 万次读）、扫 4 MiB、拍快照。
5. 恢复寄存器，跳回原厂内核。

我的判断（未验证，按可能性排序）：
- **(a)** 第 1 步对受保护区域做缓存维护触发了异常，而那时 VBAR 还是 ABL 的 → 直接进 ABL 的异常处理 → 卡死。T0 只读过 `0x81000000` 附近的普通内存，没碰这些区域。
- **(b)** `ic iallu` 在这台机器上有问题。
- **(c)** C 代码里有访存异常，而 resume 模式对故障的处理是"记下来后原地返回"——同一条指令再错一次，死循环。
- **(d)** 从 ramoops 区取指令执行不正常。

T0 证明了：入口钩子、往 `0x9f800100` 一带写记录、MMU 关着执行、原样跳回原厂内核，这四件事都没问题。

### 5.3 和旧线索的关系
旧交接把 mainline 的死亡点缩到了 `__pi_map_range` 的 `ldr x4,[x19]`（0x4d265d4），报 level 1 translation fault，发生在 MMU 第一次打开之后；但"按实测寄存器逐指令模拟却不出 fault"，矛盾没解开。旧探针自己会动 SCTLR、还可能在 VBAR 没装好的阶段触发异常，数据可能被污染。
新框架的 T4（`--host mainline --stop 2`）的用途就是：**内核一行不改地跑到 `__primary_switched`，第一处异常的完整现场（ESR/FAR/ELR、全部通用寄存器、SCTLR/页表寄存器、页表内存快照）原样记下来**，把这个矛盾了结。它还没上过板。

---

## 6. 框架怎么工作（细节看 `tools/harness/README.md` 和源码注释）

```
boot 分区镜像 = UNCOMPRESSED_IMG 头 + [内核镜像：入口第一条指令改成跳进洞穴 + 洞穴代码]
                + 零填充 + LZ4 压缩的原厂内核（带校验头）+ mainline 设备树 + 原厂设备树
ramdisk：SHRP 的
```
- **洞穴**（在内核镜像里，MMU 开关都能执行）：stage 0 入口、三个 mainline 钩子、异常向量、`fallback_entry`（MMU 开着也能安全落地）、`st2_resume`、内嵌的 stage 2。
- **stage 2**（C 代码，拷到 ramoops 区 `0x9f840000`，栈和引导块在 `0x9f87f000`）：记录 TLV（STATE / MEM / FAULT / LOG / SUM / HANDOFF / FOUND）、校验和、找 blob、LZ4 解压、把原厂内核交回去。
- **三个实验**：
  - `--host stock --mode probe`：T0，已成功。
  - `--host stock --mode resume`：T1，记录完原样继续进原厂内核。**上板卡死，见 §5.2。**
  - `--host stock --mode handoff`：记录完把原厂内核解压回去再交接，验证"回程"。构建通过仿真，没上板。
  - `--host mainline --stop 0/1/2`：mainline 内核。构建通过，没上板。
- 每次构建都会自动跑两道检查：`hosttest`（在 Mac 上原生执行 stage 2 的 C 代码）和 `emu.py`（Unicorn 逐指令仿真 MMU 关着的路径）。

各镜像的哈希和上板结果在 `tools/harness/evidence/builds_2026-12-19.json`。只有 T0 镜像（`c13bf1de2cfaa8f1`）和 T1 镜像上过板。

---

## 7. 下一步（建议顺序）

1. **T2：自带故障保护的微型探针**，定位 §5.2 的卡死。思路：还是放在首页填充区，和 T0 一样进入；把 VBAR 指向首页自己（`0x80080000`，"当前 EL、SP_ELx 的同步异常"入口在 `+0x200`，SError 入口在 `+0x380`）；然后逐项试 `ic iallu`、`tlbi vmalle1`、读 / `dc civac` 每个保留区、1 MiB 的 `dc civac` 计时、往 `0x9f87f000` 写、从 `0x9f841000` 执行、切栈、不缓存拷贝计时。每一步前后往记录里打一个事件 `{step, kind, esr, far, elr, ticks}`；出异常就记下来、`ELR += 4` 跳过继续。这样无论哪一步出错，手机照样回 SHRP，记录里直接写着卡在哪一步、为什么。
   `tools/harness/probe2.S` 是我写的草稿，**没有汇编过、没有上过板**，已知还缺：SError 的向量入口和处理程序；异常次数上限（超过就直接收尾）；事件指针越界保护；返回前把挂起的 SError 放掉（临时打开 A 位十来毫秒）；入口 x4–x7 的保存恢复；记录头（签名 + 长度）提前写好并随事件更新，这样即使触发复位，下一次开机也读得到；在 `0x9f87f000` 那一页放一个 `{magic, 次数}` 的"尝试计数"，复位循环时第二次开机直接进原厂内核，不至于无限重启。`build.py` 也要跟着改：按页基址 `0x80080000` 链接、覆盖 `[0x40,0x800)`、`build.json` 里 `cave_pa = 0x80080000`；`decode_rec.py` 加事件解析（缓冲偏移 `0x200` 起，每个 32 字节）；`emu.py` 多映射 `0x9b000000–0xa0000000`。
2. **按 T2 的结果重做 stage 0**：只保留被证明安全的操作；凡是记录阶段出的故障，一律"记下来 → 直接回原厂内核"，**不要原地恢复**（避免 §5.2 的 (c)）。
3. 上板 T1 → handoff → **T4（mainline stop 2）**，拿到真实的第一处故障现场。拿到后把 `ELR` 换算成链接地址（减 `0x7d500000`）对符号，配合页表快照了结 §5.3 的矛盾。
4. 按根因改内核源码 / 配置 / 设备树（顺带补上 §4.7 那段保留区），重新构建，验证 mainline 真正启动。
5. 可选但很值：`brew install qemu`。有了 `qemu-system-aarch64 -M virt -cpu cortex-a55`，就能仿真异常向量路径和"MMU 打开"的路径（Unicorn 两样都不行），上板前的把握会大很多。
6. 收尾别忘：`bash home_base.sh restore`，把 `bringup-local/` 的情况告诉用户（659 MB，可以随时删）。

---

## 8. 命令速查

```bash
cd /tmp/m16sp-build
python3 build.py --host stock --mode probe --build-id T0        # T0（或别的 --build-id）
python3 run.py --image out/stock_probe_T0/boot.img --timeout 180
python3 decode_rec.py out/runs/<目录>/record.bin               # 单独解码（run.py 会自动做）
python3 build.py --host stock --mode resume                    # T1（目前上板会卡死，先做 T2）
python3 build.py --host stock --mode handoff
python3 build.py --host mainline --stop 2
bash home_base.sh verify ; bash home_base.sh restore
# 任何 adb / fastboot 命令都必须带 -s 973QAEVP9D3HQ
```

---

## 9. 其它注意

- 叫用户回 fastboot 之前，先 `fastboot devices` 看一眼在不在。
- `run.py` 刷之前会先 `fastboot erase boot`，为了清掉上一个更大镜像留下的 AVB 尾巴；`Fetching super … FAILED unknown command` 是无害的。
- 用户的旧偏好（来自上一份交接）：每次回答先把用户的问题用地道英语复述一遍（B1 水平）；用户对反复失败不满，希望先想清楚再动手；不要在磁盘留超大临时文件。
- 旧探针（`tools/probes/`，涂色 / 条码）已被用户否定，不要再用；里面的反汇编模拟器（`tools/probes/analysis/`）可以参考。
