# ILCE-7RM3 (A7R3 v3.10) Flash 固件修改与验证 (`feat/flash-mods`)

本分支独立于纯 RAM 注入分支（`feat/native-tab7-a1`），用于存放需要修改非 Boot Flash 分区的工具与验证脚本。

> **安全红线**：**严禁修改 Boot 分区（`nflashaB0`）或分区表！** 本目录下的所有修改仅针对业务分区（如 `partition_3` `/system/av-cam.bin`、`partition_2` `/setting/Backup.bin`），且**不得覆盖原始提取备份**。

---

## 1. 14-bit B 门（`av-cam.bin` v3 补丁，单扇区 96 字节跨度 / 9 处改动字节）

- **适用固件**：ILCE-7RM3 v3.10（`partition_3/av-cam.bin`）
  - 大小：`18,268,416` 字节（`0x116c100`）
  - 原版 SHA-256：`35e3ff3f931fa725928ab8c7493d4b9842e1f90c3fa7b90ab4e23274256dd800`
  - v3 补丁后 SHA-256：`49d113aab9af432c9acd40a53cc563fd6e4c9ff5024674d3a9af128c2ce32f20`
- **补丁原理**：
  - BULB 单拍实际使用 `CaptureMode = 0x00` 进入 `0x345998`（`tbh case 0x00 -> 0x345a02`），原厂逻辑被两道门锁连续拦截：第一道是 `0x345b56` 检查 `[r4 + #0x7f6]`（曝光 >1s / BULB 标志），第二道是曝光前 `0x34be6c(r4, 0)` 对 `is_bulb==1` 强行置位 `[r4 + #0x6390] = 1`，在 `0x345b14` 再次退出回 12-bit。
  - v3 补丁在单个 512 字节 FAT 扇区（`0x345a00..0x345bff`）内的 `0x00345AFE..0x00345B5D`（96 字节跨度，仅改 9 个字节）重排检查分支：
    - `0x345afe`: `2a d0`（`beq #0x345b56`）→ `05 d0`（`beq #0x345b0c`）
    - `0x345b0a`: `24 e0`（`b #0x345b56`）→ `00 bf`（`nop`）
    - `0x345b14`: `1b bb`（`cbnz r3, #0x345b5e`）→ `fb b9`（`cbnz r3, #0x345b56`）
    - `0x345b56..0x345b5d`: `94 f8 f6 37 00 2b d6 d0`（检查 `[r4 + #0x7f6]`）→ `d4 f8 b8 31 00 2b db d0`（改为检查 `SET_LONG_EXP_NR` 菜单状态 `[r4 + #0x1b8]`，若为 `0` 则放行进入 `0x345b16` 升级 14-bit 读出模式 `0x37 / 0x38 / 0x50 / 0x51`）
  - 仅在长曝光降噪（LENR）关闭时放行 BULB 14-bit 读出；当 LENR 开启（`[r4 + #0x1b8] != 0`）或普通单拍开启 LENR 时自动回退 12-bit，避免与暗场减法流水线产生位宽冲突。

### 生成与校验补丁固件

```powershell
# 生成打好补丁的 av-cam_14bit_bulb.bin（默认输出到 flash_mods/out/，已被 *.bin 忽略）
python flash_mods/patch_avcam_14bit_bulb.py

# 校验已生成镜像（核对大小、96 字节上下文窗口、v3 SHA-256 及相对原版仅差 9 个字节）
python flash_mods/patch_avcam_14bit_bulb.py --verify flash_mods/out/av-cam_14bit_bulb.bin
```

### 实机刷写与一键回滚（USB Service Mode）

[flash_avcam_14bit_bulb.py](flash_avcam_14bit_bulb.py) 通过 USB Service Mode 在机内直接完成单扇区原地补丁与完整哈希复核（仅修改 `/system/av-cam.bin` 偏移 `0x00345AFE..0x00345B5D`，若检测到旧版 v1 `0x00345B14` 或 v2 `0x003459F0` 补丁会自动先安全还原再升级，不碰 Boot 分区、分区表或原厂备份）：

1. **只读预检**（核对 `/system`、`/log` 挂载、原版/补丁 MD5/SHA-1 与 `/dev/nflasha5` 热启快照状态）：
   ```powershell
   python flash_mods/flash_avcam_14bit_bulb.py --status
   ```
2. **安全刷写**（强制先拷贝至 `/log/av-cam.test` 执行原地演练并校验 MD5/SHA-1，通过并清理后再以 `O_RDWR` 原地写入 `/system/av-cam.bin`、`fsync` 并二次校验全文件哈希）：
   ```powershell
   python flash_mods/flash_avcam_14bit_bulb.py --flash
   ```
3. **一键回滚**（同样先在 `/log/av-cam.test` 预演验证，再还原为原版并复核原厂 MD5/SHA-1）：
   ```powershell
   python flash_mods/flash_avcam_14bit_bulb.py --rollback
   ```

> 如需在刷写后恢复 Windows 原生 `USBSTOR` 驱动，可在上述命令后追加 `--restore-driver`，或运行 `python tools/a7r3_addon_console.py restore-driver`。

---

## 2. 实机拍摄测试与真·14-bit ARW 检验

### 实拍参数清单
- 档位：`M` 档 → 快门调至 `BULB`
- 驱动模式：`单拍`
- 影像质量：`RAW` → RAW 文件类型：**`未压缩`**
- `长时曝光降噪（LENR）`：**`关`**
- `静音拍摄`：`关`（机械快门先测基准；可选加测静音电子快门 / APS-C）
- 建议样本（同一固定光圈/ISO，对着有平滑亮暗渐变的被摄体）：
  1. 对照组：`2"` 或 `4"` 常规单拍（原厂 14-bit 基准）
  2. 实验组 A：`BULB` 约 `3~5 秒`
  3. 实验组 B：`BULB` 约 `35~40 秒`（验证超 30s 稳定性）

### 运行像素级检验

```powershell
# 运行内置合成测试（验证脚本自身逻辑）
python flash_mods/verify_arw_14bit.py --self-test

# 检验实拍 ARW 文件
python flash_mods/verify_arw_14bit.py <path\to\control.arw> <path\to\bulb_5s.arw> <path\to\bulb_40s.arw>
```

判定真 14-bit 的核心依据：
1. `WhiteLevel == 16383`（12-bit 原厂为 `16380`）
2. 未压缩中间调像素 `val % 4` 在 `0 / 1 / 2 / 3` 四个余数桶中**近似 25% 均匀分布**（12-bit 左移会集中在单一余数桶，直方图出现 4 格缺 3 格的锯齿）。

---

## 3. 原生 4:3 纵横比（`Backup.bin` 94 项尺寸表 + 纯 RAM 原厂菜单解锁；1:1 已尝试并搁置）

- **原理说明**：
  - A7R3 固件底层（`av-cam.bin` / `libObj.so` / `CautionConfig.so`）已内置完整四画幅流水线及 `4:3` / `1:1` 原厂图标资源，仅在两处做了机型屏蔽（实机验证：**4:3 完整可用，1:1 拍摄会崩溃，见下方说明**）：
    1. `/setting/Backup.bin` 中 `4:3` / `1:1` 预留的 94 项属性（L/M/S 分辨率与像素数、基准画幅、JPEG 缓冲大小、JPEG 估算体积表）原厂填为 `0` 或 `4×3`/`1×1` 占位符；
    2. 只读 `/usr/lib/CautionConfig.so` 将纵横比根节点 `cmnViewSettingNodeRootStlImageAspectRatio` 的子节点从 4 项 `Default`（`3:2 / 16:9 / 4:3 / 1:1`）收窄为 2 项 `Type01`（`3:2 / 16:9`）。
  - 本方案**不修改只读 `/usr` 分区**，通过 [flash_backup_aspect_43_11.py](flash_backup_aspect_43_11.py) 填补 `/setting/Backup.bin` 预留表，并在纯 RAM 模块 [a7r3_native_tab7.c](../src/modules/a7r3_native_tab7.c)（[demo_native_tab7_ram.so](../prebuilt/demo_native_tab7_ram.so)）中给纵横比节点补上 `4:3`，并在 4:3 下补出「JPEG 影像尺寸」的 L / M / S 三档（`7072×5304` / `4592×3448` / `3536×2656`，可切换、可读回）。

### 写入与回滚 `Backup.bin` 纵横比表（USB Service Mode）

```powershell
# 1. 只读状态检查
python flash_mods/flash_backup_aspect_43_11.py --status --restore-driver

# 2. 写入 94 项 4:3 / 1:1 参数（写入前强制自动保存完整 Backup_orig_before_aspect43_11.bin 与 JSON 快照，写后全部读回校验）
python flash_mods/flash_backup_aspect_43_11.py --flash --restore-driver

# 3. 一键回滚全部 94 项至原厂初始值
python flash_mods/flash_backup_aspect_43_11.py --rollback --restore-driver
```

### 1:1 为什么没有开放

`Backup.bin` 里仍写入了 1:1 的预留项，但 RAM 模块**不显示 1:1**：切到 1:1 后按快门，相机黑屏约 5 秒后重启，写卡灯不亮、不留文件（只拍 RAW 也一样）。
曾尝试把 `av-cam.bin` 中 IDT 画幅 `1:1 -> 4` 的 4 处改成 `0`（[patch_avcam_1x1.py](patch_avcam_1x1.py) / [flash_avcam_1x1.py](flash_avcam_1x1.py)），实机无效，已回滚。
详细过程与可观测性问题见 [ASPECT_43_11_PROGRESS.md](ASPECT_43_11_PROGRESS.md)。

写入完成并**扣电池冷启**后，使用 `一键注入拓展菜单.bat`（或 `deploy_ram.py`）注入新版 RAM 模块，即可在相机原厂 **拍摄设置1 -> 纵横比** 中直接看到并选择 **`4:3`**，并在 **JPEG 影像尺寸** 中切换 L / M / S。

> 4:3 的正确输出依赖已写入闪存的 `Backup.bin`；RAM 模块只负责菜单，关机即清除，每次开机需重新注入。
> RAM 模块还会把日志镜像到 `/log/addon_persist.log`（逐行 fsync，重启后仍在，便于排查崩溃）。

---

## 4. 回滚方法

- **14-bit B 门**：运行 `python flash_mods/flash_avcam_14bit_bulb.py --rollback --restore-driver`，或将原版 `av-cam.bin`（SHA-256 `35e3ff3f931fa725928ab8c7493d4b9842e1f90c3fa7b90ab4e23274256dd800`）写回 `partition_3`（`/system/av-cam.bin`）。
- **4:3 纵横比**：运行 `python flash_mods/flash_backup_aspect_43_11.py --rollback --restore-driver` 恢复 `/setting/Backup.bin` 全部 94 项；纯 RAM 菜单解锁仅驻留内存，关机即自动清除。
