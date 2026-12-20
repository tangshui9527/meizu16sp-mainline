# 上机实验框架（pstore 盲传）

在**没有串口、没有可用屏幕**的手机上做早期启动调试的框架。原理与搭建步骤详见 `docs/HARNESS.md`；实测结论详见 `docs/FINDINGS.md`。

一句话：把要研究的内核和一小段"洞穴代码"打进 boot 镜像。洞穴代码在内核入口把现场写进
ramoops 区（`0x9f800000`，原厂内核的 pstore 控制台分区），最后让原厂内核照常启动进
SHRP；在 SHRP 里读 `/sys/fs/pstore/console-ramoops-0` 就是记录。不靠屏幕、不靠拍照。

| 文件 | 作用 |
|---|---|
| `build.py` | 组装 `boot.img`：`--host stock --mode probe/probe2/resume/handoff`（`--steps` 掩码、`--check-handoff`）或 `--host mainline --stop N`；随后自动跑 `hosttest` 和 `emu.py` |
| `cave.S` | 洞穴（在内核镜像内，MMU 开关都能执行）：stage0 入口钩子、主线钩子 H1/H3/H4、`st2_resume`、`fallback_entry`、`vec_common`、`st2_install`、异常向量、内嵌 stage 2 |
| `st2.c` `st2_entry.S` `st2.ld` | stage 2：复制到 `0x9f840000` 的 C 代码 —— 写记录、校验和、内存快照、找 blob、LZ4 解压、移交原厂内核（带 bootloader 原始系统寄存器）、`st2_check` 计时 |
| `lz4.c` | 按字节/对齐字拷贝和 LZ4 解码（`-mstrict-align`，MMU 关着也能跑） |
| `probe.S` | T0 探针，**已上板成功**：约一百条指令，只放在原厂内核首页填充区 `0x80080040` |
| `probe2.S` | T2 容错探针，**已上板**：M0/M1/M4 成功、M2 卡死（读保留区）；带 `--steps` 掩码 |
| `emu.py` | Unicorn 指令级仿真（只能仿真 MMU 关着的路径） |
| `hosttest.c` `host_glue.h` | 在宿主机上原生执行 stage 2 的 C 代码 |
| `decode_rec.py` | 记录解码（含 T2 事件表）；`run.py` 会自动调用 |
| `run.py` | 刷写 → 等手机自己回 SHRP → 校验分区 → 取记录 → 解码 |
| `home_base.sh` | `verify` / `restore`：确认或恢复基地 |
| `lz4test.c` `sumtest.c` `tc_test.c` | 拷贝、校验和、记录格式的小测试 |
| `evidence/` | T0 / T2 M0,M1,M4 / T1b 的原始记录与解码文本；全部构建的哈希与上板结果 `builds_2026-12-19.json` |

## 哪些是真机验证过的

- ✅ `--host stock --mode probe`（T0）、`--mode probe2`（M0/M1/M4）、`--mode resume`（T1b，sweep 限定镜像自身）
- ❌ `--mode handoff`（H1/H2 卡死在魅族 LOGO；H3 `--check-handoff` 仅仿真通过）——未解决
- ⬜ `--host mainline`（T4 stop 0/1/2）——从未上板

## 命令

```bash
cd tools/harness
export M16SP_SERIAL=<你的设备序列号>
python3 build.py --host stock --mode probe  --build-id T0
python3 build.py --host stock --mode probe2 --steps 0x63 --build-id M4
python3 build.py --host stock --mode resume --check-handoff --build-id H3
python3 run.py --image out/stock_probe_T0/boot.img --timeout 180
python3 decode_rec.py <record.bin>
bash home_base.sh verify ; bash home_base.sh restore
```

依赖：`/opt/homebrew/opt/llvm/bin/{clang,ld.lld,llvm-objcopy,llvm-objdump,llvm-nm}`、`dtc`、python 模块 `lz4`、`pyenv` 里的 Unicorn 2.1.4（`emu.py` 用）。
`build.py` 目前写死了 `/tmp` 下的路径（`/tmp/rescue-variants/Image-toff7`、`dtb7_sym_mem_mp.dtb`、`/tmp/m16sp-analysis/shrp/…` 的 SHRP 镜像）；`parts/` 从 SHRP 镜像和原厂 boot 镜像拆出（见 `docs/HARNESS.md` §2），已在 `.gitignore` 中排除。