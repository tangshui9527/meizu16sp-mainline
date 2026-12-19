# 上机实验框架（pstore 回传）

把要研究的内核和一小段"洞穴代码"打进 boot 镜像。洞穴代码在内核入口把现场写进
ramoops 区（`0x9f800000`，原厂内核的 pstore 控制台分区），最后让原厂内核照常启动进
SHRP；在 SHRP 里读 `/sys/fs/pstore/console-ramoops-0` 就是记录。
不靠屏幕、不靠拍照，数据自己能取回。设计、结论和下一步见 `docs/HANDOFF_V2.md`。

| 文件 | 作用 |
|---|---|
| `build.py` | 组装 `boot.img`：`--host stock`（原厂内核当宿主，`--mode probe/resume/handoff`）或 `--host mainline`（`--stop N`）；随后自动跑 `hosttest` 和 `emu.py` |
| `cave.S` | 洞穴（在内核镜像内，MMU 开关都能执行）：stage0 入口钩子、mainline 的 H1/H3/H4 钩子、`st2_resume`、`fallback_entry`、`vec_common`、`st2_install`、异常向量、内嵌 stage 2 |
| `st2.c` `st2_entry.S` `st2.ld` | stage 2：复制到 `0x9f840000` 的 C 代码 —— 写记录、校验和、内存快照、找 blob、LZ4 解压、移交原厂内核、故障记录 |
| `lz4.c` | 按字节/对齐字拷贝和 LZ4 解码（`-mstrict-align`，MMU 关着也能跑） |
| `probe.S` | T0 探针，**已上板成功**：约一百条指令，只放在原厂内核首页填充区 `0x80080040` |
| `probe2.S` | T2 自保护探针的草稿，**未汇编、未上板**，缺的东西见交接文档 |
| `emu.py` | Unicorn 指令级仿真（只能仿真 MMU 关着的路径） |
| `hosttest.c` `host_glue.h` | 在 Mac 上原生执行 stage 2 的 C 代码 |
| `decode_rec.py` | 记录解码；`run.py` 会自动调用 |
| `run.py` | 刷写 → 等手机自己回 SHRP → 校验分区 → 取记录 → 解码 |
| `home_base.sh` | `verify` / `restore`：确认或恢复基地 |
| `lz4test.c` `sumtest.c` `tc_test.c` | 拷贝、校验和、记录格式的小测试 |
| `evidence/` | T0 的原始记录与解码文本、各镜像的哈希与结果 |

```bash
cd /tmp/m16sp-build
python3 build.py --host stock --mode probe --build-id T0      # 组装并仿真
python3 run.py --image out/stock_probe_T0/boot.img --timeout 180
bash home_base.sh verify
bash home_base.sh restore    # 实验结束后回基地
```

依赖：`/opt/homebrew/opt/llvm/bin/{clang,ld.lld,llvm-objcopy,llvm-objdump,llvm-nm}`、
`dtc`、python 模块 `lz4`、`/tmp/m16sp-build/pyenv` 里的 Unicorn 2.1.4（`emu.py` 用）。
`build.py` 目前写死了 `/tmp` 下的路径（`/tmp/rescue-variants/Image-toff7`、`dtb7_sym_mem_mp.dtb`、
`/tmp/m16sp-analysis/shrp/…` 的 SHRP 镜像）；这些文件的持久副本在仓库根目录的
`bringup-local/`（不入库），恢复方法见 `docs/HANDOFF_V2.md` §3。
