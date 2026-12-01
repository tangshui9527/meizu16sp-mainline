# Meizu 16s Pro（`m1973`）Flyme 原厂固件提取清单

主线 Linux 内核不会随代码仓库分发任何高通/魅族私有固件。手机到货后，请先使用 `tools/backup-partitions.sh` 备份原厂分区，再在设备上运行 `tools/extract-stock-firmware.sh` 将固件放入 Debian 13 merged-usr 路径 `/usr/lib/firmware/`（**禁止**破坏 `/lib -> usr/lib` 软链接）。

## 1. 固件来源分区与目标路径映射

| 子系统 | 原厂分区来源 | 关键固件文件 | Debian 13 目标路径 |
| :--- | :--- | :--- | :--- |
| **GPU（Adreno 640）** | `modem` (`/vendor/firmware_mnt/image/`) + `vendor` (`/vendor/firmware/`) | `a640_zap.mbn`（或 `a640_zap.mdt` + `a640_zap.b0*`）、`a640_sqe.fw`、`a640_gmu.bin` | `/usr/lib/firmware/qcom/sm8150/meizu/m1973/`（以及 `/usr/lib/firmware/qcom/` 通用 `a640_sqe.fw`/`a640_gmu.bin`） |
| **Wi-Fi（WCN3998 / `ath10k_snoc`）** | `modem` (`/vendor/firmware_mnt/image/`) | `wlanmdsp.mbn`、`bdwlan*.bin`（需确认板级 `board-2.bin` 映射） | `/usr/lib/firmware/ath10k/WCN3990/hw1.0/` 与 `/usr/lib/firmware/qcom/sm8150/meizu/m1973/` |
| **蓝牙（WCN3998 Cherokee）** | `bluetooth` (`/vendor/bt_firmware/image/`) | `crbtfw21.tlv` / `crbtfw32.tlv`、`crnv21.bin` / `crnv32.bin` | `/usr/lib/firmware/qca/` |
| **Modem（MPSS）** | `modem` (`/vendor/firmware_mnt/image/`) | `modem.mbn`（或 `modem.mdt` + `modem.b*`）、`mba.mbn`、`mcfg_sw/` | `/usr/lib/firmware/qcom/sm8150/meizu/m1973/` |
| **ADSP（音频 DSP）** | `modem` + `dsp` (`/vendor/dsp/`) | `adsp.mbn`（或 `adsp.mdt` + `adsp.b*`）、`adspr.jsn`、`adspua.jsn`、`adsps.jsn` | `/usr/lib/firmware/qcom/sm8150/meizu/m1973/` |
| **CDSP（计算 DSP）** | `modem` + `dsp` | `cdsp.mbn`（或 `cdsp.mdt` + `cdsp.b*`）、`cdspr.jsn` | `/usr/lib/firmware/qcom/sm8150/meizu/m1973/` |
| **SLPI（传感器 DSP）** | `modem` + `dsp` | `slpi.mbn`（或 `slpi.mdt` + `slpi.b*`）、`slpir.jsn`、`slpius.jsn` | `/usr/lib/firmware/qcom/sm8150/meizu/m1973/` |
| **Venus（视频编解码）** | `modem` / `vendor` | `venus.mbn`（或 `venus.mdt` + `venus.b*`） | `/usr/lib/firmware/qcom/sm8150/meizu/m1973/` |
| **IPA（如后续启用）** | `modem` / `vendor` | `ipa_fws.mbn`（默认 `blacklist ipa`） | `/usr/lib/firmware/qcom/sm8150/meizu/m1973/` |
| **Audio（音频拓扑与功放）** | `vendor` (`/vendor/etc/` & `/vendor/firmware/`) | `mixer_paths*.xml`、Smart PA 校准文件（如 `cs35l41*.bin` 或 `tfa98xx.cnt`，到货确认） | 仅作配置提取参考，写入 `/usr/share/alsa/ucm2/Qualcomm/sm8150/` |

## 2. 若原厂提供分片 `.mdt` + `.b00..bXX` 而非单文件 `.mbn`

使用 `pil-squasher` 将分片镜像合并为单文件 `.mbn`（或在 DTS 中改写为 `.mdt`）：

```bash
# 示例：将 adsp.mdt + adsp.b* 合并为 adsp.mbn
pil-squasher /usr/lib/firmware/qcom/sm8150/meizu/m1973/adsp.mbn adsp.mdt
pil-squasher /usr/lib/firmware/qcom/sm8150/meizu/m1973/a640_zap.mbn a640_zap.mdt
pil-squasher /usr/lib/firmware/qcom/sm8150/meizu/m1973/modem.mbn modem.mdt
```

## 3. WCN3998 `board-2.bin` 校准文件说明

若 `dmesg | grep ath10k` 提示找不到对应 `board-2.bin` 条目，可用 `ath10k-bdencoder` 将从原厂提取的 `bdwlan*.bin` 打包进 `/usr/lib/firmware/ath10k/WCN3990/hw1.0/board-2.bin`，或配合 Debian `firmware-atheros` 包使用。
