# ILCE-7RM3 (A7R3 v3.10) Flash 固件修改与验证 (`feat/flash-mods`)

本分支独立于纯 RAM 注入分支（`feat/native-tab7-a1`），用于存放需要修改非 Boot Flash 分区的工具与验证脚本。

> **安全红线**：**严禁修改 Boot 分区（`nflashaB0`）或分区表！** 本目录下的所有修改仅针对业务分区（如 `partition_3` `/system/av-cam.bin`、`partition_2` `/setting/Backup.bin`），且**不得覆盖原始提取备份**。

---

## 1. 14-bit B 门（`av-cam.bin` 2 字节补丁）

- **适用固件**：ILCE-7RM3 v3.10（`partition_3/av-cam.bin`）
  - 大小：`18,268,416` 字节（`0x116c100`）
  - 原版 SHA-256：`35e3ff3f931fa725928ab8c7493d4b9842e1f90c3fa7b90ab4e23274256dd800`
- **补丁原理**：
  - 文件偏移 `0x00345b14`：`cbnz r3, #70`（`1b bb`）→ `nop`（`00 bf`）
  - 保留 `[r4 + #2038]`（长曝光降噪 LENR）门控不动：仅在 LENR 关闭时放行进入 14-bit 读出模式（IMX251 `55 / 80 / 56 / 81`），同时保持 LENR 开启时回退 12-bit 以规避暗场减法潜在的位宽不匹配风险。

### 生成与校验补丁固件

```powershell
# 生成打好补丁的 av-cam_14bit_bulb.bin（默认输出到 flash_mods/out/，已被 *.bin 忽略）
python flash_mods/patch_avcam_14bit_bulb.py

# 校验已生成镜像（核对大小、上下文窗口及相对原版仅差 0x345b14..0x345b15 两字节）
python flash_mods/patch_avcam_14bit_bulb.py --verify flash_mods/out/av-cam_14bit_bulb.bin
```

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

## 3. 回滚方法

将原版 `av-cam.bin`（SHA-256 `35e3ff3f931fa725928ab8c7493d4b9842e1f90c3fa7b90ab4e23274256dd800`）写回 `partition_3`（`/system/av-cam.bin`）即可 100% 恢复原厂状态。
