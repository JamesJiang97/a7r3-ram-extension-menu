# ILCE-7RM3 (A7R3 v3.10) 原生 4:3 / 1:1 纵横比解锁进度与交接文档

## 0. 2026-12-03 更新（Linux 分支；以本节为准，其后章节为早期交接记录）

**4:3 已实机验证可用；1:1 已尝试并搁置（见本节末尾），菜单中默认隐藏 1:1。**

- 取景黑边、回放比例、JPEG（L 7072×5304 / M 4592×3448 / S 3536×2656）、ARW 裁切标签
  （Sony 私有 0x74C7/0x74C8：origin (440,8)，size 7072×5304）均正确。
  第 3.3 节「4:3 输出仍为 3:2」的现象在写入 `Backup.bin` 后已不存在，
  §3.3 中 `av-cam.bin @0x016b1c` 并非阻塞点。
- 「JPEG 影像尺寸」菜单在 4:3 下已可打开、显示并**可切换**（纯 RAM，`a7r3_native_tab7.c`）：
  1. `getSubNode` 虚表钩子给尺寸根节点补 3 个 4:3 子节点（`L_38M 0x5b / M_16M 0x5d / S_9_4M 0x5e`），
     节点需显式设置 `selectable/physical/state=1`（静态源节点未初始化）；
  2. `CmnViewProcessDataMgr` 的 `isDisable/isGrayout(proc 0, val)` 在 4:3 下对这三个值放行；
  3. proc 0 handler（`viewUnified2.so`，vtable 数据 `0x890c38+8`）自带 `isDisable(val)`（slot 19，
     `0x44bcb8`）在 `setValue` 内部拒绝非当前画幅的值，需同样放行；
  4. handler 的 `getValue` 依据机型表（本机型码 0xd，`0x44b764`）只含 3:2/16:9 两行，4:3 读回得 0x69 即失败，
     因此在 manager `get_value` 钩子里为 4:3 记住 L/M/S 等级并回填（等级仍由固件保存）。
- 画幅枚举：`get_value(proc 3)`：3:2=0，16:9=1，4:3=2，1:1=3；handler 内部（key 0x156）：4:3=0，3:2=1，16:9=2，1:1=3。
- **依赖**：4:3 的正确输出依赖已写入闪存的 `Backup.bin` 94 项（`flash_backup_aspect_43_11.py`）。
  纯 RAM 部分只负责菜单解锁与尺寸选单，不能单独让未改 `Backup.bin` 的机器输出正确 4:3。
- 诊断日志已移除。RAM 模块新增持久日志 `/log/addon_persist.log`（vfat/NAND，逐行 fsync，带开机毫秒时间戳，
  跨注入保留，超过 256 KB 截断）；原 `/tmp_bt/addon.log`（tmpfs，重启即失）照旧。

### 1:1 尝试与结论（搁置）
- 实机现象：切到 1:1 按快门后黑屏约 5 秒再重启，**写卡灯不亮，没有留下任何文件**，只拍 RAW 也一样。
  刷 `av-cam.bin` 补丁前后症状完全相同。
- 做过的事：
  1. `flash_mods/patch_avcam_1x1.py` / `flash_avcam_1x1.py`：把 IDT 内部画幅 `1:1 -> 4` 的 4 处 `movs #4` 改为 `#0`
     （0x564244 / 0x564610 / 0x56b230 / 0x56b7f8），已实机刷入并验证 MD5，无效，**已回滚**到 v3 14-bit BULB
     （md5 785148a9…，sha1 ef5d4f07…）。
  2. RAM 里曾为 1:1 解锁 L_28M(0x5c) / M_12M(0x12) / S_7_1M(0x5f) 尺寸节点，菜单可选、读回正常，
     崩溃依旧，已移除。
- 结论：「IDT 拒绝 aspect 4」不是（至少不是唯一的）原因。崩溃发生在写卡之前，未能定位。
  `SA_PARAM_ASPECT_RATIO_SET_FIELD!` 只是非致命的错误分支（文字 printf 已被编译成空函数）。
- 可观测性问题：RTOS 日志是二进制 ULog（`0x647714+` 打包后经 `0x74b7c` 发往日志任务）；Linux 侧 `libObj` 经 `/dev/mem`
  读取，区域地址由内核 `ulogio` 驱动提供（本机对 area 0x11 报 invalid）。`/proc/klog` 只含本次开机内核日志。
  若要继续，需先找到 ULog 区域并在崩溃前持续抄到 `/log`。
- 固化（不用每次注入）未做：`/usr` 是 `nflasha15` 上的 ext2 只读系统分区，开机脚本在 initrd 里，
  可写分区（`/system /setting /log /etc`）没有自动加载入口；静态补丁两个 `.so` 有变砖风险，先备份分区再评估。
---

## 1. Git 与相机当前状态

### 1.1 Git 提交状态
- **14-bit BULB (v3)** 已完成实机硬件验证并提交至分支 `feat/flash-mods`：
  - Commit: `5b82288` (`feat(flash-mods): implement hardware-verified v3 14-bit BULB patch and USB flasher`)，基于 `8bd977c`。
  - 无需对 14-bit BULB 补丁做额外提交。
- 当前工作区未提交改动均为 `4:3` / `1:1` 纵横比实验相关文件：
  - `flash_mods/flash_backup_aspect_43_11.py`（`Backup.bin` 94 项纵横比属性刷写与回滚脚本）
  - `src/modules/a7r3_native_tab7.c`、`prebuilt/demo_native_tab7_ram.so`（纯 RAM `CautionConfig.so` 纵横比菜单解锁）
  - `tools/a7r3_addon_console.py`、`tools/deploy_ram.py`（日志摘要输出与 `im.elf` 非 158 PID 偏移兼容修复）
  - `flash_mods/README.md`

### 1.2 相机当前闪存与备份状态
- `/system/av-cam.bin`：v3 14-bit BULB 补丁（`9` 字节原子差量，稳定运行中）。
- `/setting/Backup.bin`：已写入 94 项 `4:3` 与 `1:1` 预留属性（94/94 回读校验通过）。
- **原始完整备份（未触碰）**：
  - `flash_mods/out/Backup_orig_before_aspect43_11.bin`（`1,277,738` bytes）
  - `flash_mods/out/backup_aspect43_11_orig.json`（94 项原值快照）
  - 随时可执行以下命令无损还原原厂 `Backup.bin`：
    ```powershell
    python flash_mods/flash_backup_aspect_43_11.py --rollback --restore-driver
    ```

---

## 2. 已完成并验证通过的部分

1. **`/setting/Backup.bin` 94 项属性写入完成**
   - 12 项 JPEG L/M/S 全画幅 & APS-C 分辨率与像素总数（`0x0005028c..0x000502c7`）。
   - 6 项基础/裁切宽高占位槽（`0x000502ce..0x000502dc`）。
   - 4 项 JPEG 缓冲 KB 槽（`0x000500a6..0x000500a7`、`0x00050259..0x0005025a`）。
   - 72 项 L/M/S × FF/APS-C × 6 档画质 JPEG 文件大小估算表。
2. **纯 RAM 纵横比菜单解锁已生效**
   - `a7r3_native_tab7.c` 通过递归扫描主菜单 `g_root_node` 与挂钩 `CautionConfig.so` `_ZTV37CmnViewSettingNodeStlImageAspectRatio` `+0xf0`（`0x00905300` -> `0x00673997` `_ZN18CmnViewSettingNode10getSubNodeEPPPS_Ri`）虚表，按属性表指纹识别根节点与 `3:2`/`16:9` 子节点，补齐 `4:3` (`selectable=3, physical=3, state=1`) 与 `1:1` (`selectable=4, physical=4, state=1`)。
   - 实机日志已确认堆上克隆节点 `0x26825108` 与静态节点 `0x17725ac0` 均成功升级（`SDK_ASPECT43_11_VTHOOK=0x1`、`SDK_ASPECT43_11_UNLOCK=0x2`），相机 MENU 与 Fn 菜单均已正常显示 `3:2`、`16:9`、`4:3`、`1:1` 四项。
3. **`im.elf` PID 偏移兼容性修复**
   - 在关闭蓝牙或开启飞行模式等启动路径下，相机 `im.elf` 实测为 `PID=151`（而非常规 `158`）。`tools/deploy_ram.py` 的 `get_verified_im_pid()` 已改为范围校验 + `/proc/{pid}/comm` + `/proc/{pid}/exe` 校验，同时保留严格的 `ILCE-7RM3` 机型校验与 `REQUIRED_IM_LIBS` 映射校验。

---

## 3. 实机测试现象与反汇编根因汇总

实机测试报告三个核心现象：
- `4:3` 可完成拍照不死机，但回放照片 RAW 与 JPEG 仍为 `3:2`；
- `1:1` 按快门直接死机重启；
- `4:3` 与 `1:1` 模式下，「JPEG 影像尺寸」菜单均为空白。

对应二进制逆向根因如下：

### 3.1 现象 A：`4:3` / `1:1` 下「JPEG 影像尺寸」菜单为空
- **根因**：`CautionConfig.so` 中 A7R3 (`0x3f`) 通过 `_ZN32CmnViewSettingNodeStillImageSize11_getSubNodeEv`（`0x6878d4`）选用 `cmnViewSettingNodesStillImageSizeType12`（`0x009a95a8`，共 12 项），其中仅包含 `3:2` 与 `16:9` 的像素节点（`L_42M / SizeL_36M / 20M_L_18M_MR / L_15M / M_18M / M_11M / SizeM_15M / M_8_9M / S_11M / S_8_9M / S_4_5M / Size_APSC_S_3_8M`）。
- 切换到 `4:3` 或 `1:1` 后，这 12 项全部被 `isValueDisable` 隐藏，导致列表为空。
- **可用内置资源**：`CautionConfig.so` 内已经存在 42MP 对应的 `4:3` / `1:1` 属性与节点，例如 `L_38M` (`0x5b`)、`L_28M` (`0x5c`)、`M_16M` (`0x5d`)、`M_12M` (`0x12`)、`S_9_4M` (`0x5e`)、`42M_S_7_1M` (`0x5f`) 及通用 `SizeL4_3_MR` (`0x26`)、`SizeL1_1_MR` (`0x20`) 等。

### 3.2 现象 B：`1:1` 拍照直接死机重启（RTOS `av-cam.bin` 硬限制）
- **根因**：RTOS `av-cam.bin` 拍摄成像、畸变与光学校正管线（`IDT` / `NSX_OPD`）未实现 `1:1`。
- `IDT_Cap` / `IDT_Pre`（`0x564224`、`0x5645f0`、`0x56b1fe`、`0x56b7cc`）对输入 `aspect` 做映射：
  - `0 (16:9)` -> `2`
  - `1 (4:3)`  -> `0`
  - `2 (3:2)`  -> `1`
  - `3 (1:1)`  -> **`4`**
- 下游至少 14 处校验分支（含 `IDT_aspect_Err` @ `0x55f30c`、`IDT_ie_aspect` @ `0x559460`、`IDT_lc_aspect` @ `0x55aa40`、`IDT_GetIDTSA` @ `0x5625b8`、`NSX_OPD_CCEC` @ `0x1b5f22`、`NSX_OPD_LC` @ `0x1b6270`、`NSX_OPD_rcrawpara` @ `0x1b6e76`、`IDT_opdtop_capdat` @ `0x5697fe`、`IDT_opdtop_strob` @ `0x5699f4` 等）均硬编码限制 `idt_aspect <= 2`（即仅允许 `4:3 / 3:2 / 16:9`）。
- 传入 `1:1 (4)` 后直接置位错误标志 `0x04000000` 并触发拍摄管线异常，导致系统重启。

### 3.3 现象 C：`4:3` 可拍但成品 RAW 和 JPEG 仍是 `3:2`
- `4:3` 在 `IDT` 中映射为 `0 (<= 2)`，因此不会触发上述 `IDT` 崩溃。
- 但以下环节对 `4:3` 存在拦截或差异：
  1. `av-cam.bin` `SA_PARAM_ASPECT_RATIO_SET_FIELD!`（`0x016b1c..0x016b26`）：显式只接受 `0 (16:9)` 与 `2 (3:2)`，`1 (4:3)` 与 `3 (1:1)` 走报错并跳过参数写入。
  2. `libObj.so` 中 `0xbf59c2`（`0xb8 = 4:3` 分支）与 `0xb7 (16:9)` / `0xb9 (3:2)` / `0x3e3 (1:1)` 的校验路径不同，`0xbb1160` 也存在对非 `0xb9 (3:2)` 返回抑制码 `0x3a` 的判断。
- 同时，RTOS 内部基础查表（`0x891dbe` 4-aspect 表：`7952×4472 / 7072×5304 / 7952×5304 / 5304×5304`、`0x346138 GetJpegDims`、`0x346218 GetMaxOrPrevDims`、`0x346514 GetBaseCropDims`、`0x38a958 RC_ConvertAspect`）静态逻辑均支持 `0..3` 四档下标。

---

## 4. 四层纵横比枚举映射速查

| 含义 | `CautionConfig` (`0x0f/0x10`) | `viewUnified2` `proc_id=3` (`0x4498dc` / `0x449b72`) | `libObj` `0x9579` (`0x6dc108` / `0xa8e76e`) | `av-cam` `SET_STILL_FORMAT msg[9]` (`0x5fee94`) | `av-cam` `Backup` 槽位映射 (`0x346138`) | `av-cam` `IDT` 内部枚举 |
|---|---|---|---|---|---|---|
| `3:2` | `0` | `1` | `0xb9` | `2` | 槽位 `2` (`7952×5304`) | `1` |
| `16:9` | `1` | `2` | `0xb7` | `0` | 槽位 `0` (`7952×4472`) | `2` |
| `4:3` | `2` | `0` | `0xb8` | `1` | 槽位 `1` (`7072×5304`) | `0` |
| `1:1` | `3` | `3` | `0x3e3` | `3` | 槽位 `3` (`5304×5304`) | `4` (被拒) |

---

## 5. 下一步排查与推进方向

### 5.1 首要只读诊断（建议先做，不改机器）
1. **实拍与 LiveView 检查**：
   - 将相机切到 `4:3`，观察屏幕实时取景左右是否出现黑边裁切（判断前端 LiveView / `libObj` 是否真正下发了 `4:3`）。
   - 用 USB 只读读取实拍 `4:3` 的 `.JPG` 实际宽高、以及 `.ARW` EXIF 中的 `DefaultCropSize`、`SonyImageWidth`、`AspectRatio` 等字段。
2. **定位断链点**：
   - 若屏幕无黑边且 `.ARW`/`.JPG` 全为 `3:2`，说明被 Linux 侧 `libObj.so`（例如 `0xbf59c2`、`0xbb1160`、`InhFeatureCheck` 动态结果 `libMWF.so`）或 `SET_STILL_FORMAT` 拦截回退；
   - 若屏幕有 `4:3` 黑边或 `.ARW` 带 `4:3` 标记而 `.JPG` 仍为 `3:2`，说明问题出在 RTOS `av-cam.bin` 编码参数（例如 `SA_PARAM_ASPECT_RATIO_SET_FIELD! @ 0x016b1c` 或 `0x346138` 的下标映射）。

### 5.2 后续可选路线
- **路线 A：先攻克 `4:3`**
  1. 在 `a7r3_native_tab7.c` 中通过同类 `getSubNode` 虚表钩子，把 `CautionConfig.so` 内置的 42MP `4:3` 尺寸节点（`L_28M` / `M_12M` 等，先核对像素值与 `Backup.bin` 对应关系）补入 `cmnViewSettingNodeRootStillImageSize` 列表。
  2. 根据第 5.1 节的诊断结果，分别定位并修复 `libObj.so`（纯 RAM hook）或 `av-cam.bin`（`0x016b1c` 等少量定向 patch）。
- **路线 B：在 `4:3` 跑通后再评估 `1:1`**
  - 需要深度分析并修改 `av-cam.bin`（例如评估将 `IDT_Cap`/`IDT_Pre` 中的 `1:1 -> 4` 映射改回 `0 (4:3)` 或 `1 (3:2)` 是否能安全通过畸变/暗角/双线性管线，或逐一补全 `1:1` 的 `IDT_GetIDTSA` 等参数），工作量与验证复杂度明显高于 14-bit BULB。
- **路线 C：安全回滚止损**
  - 如暂不继续折腾 `av-cam.bin` 拍摄管线修改：
    1. 执行 `python flash_mods/flash_backup_aspect_43_11.py --rollback --restore-driver` 将 `/setting/Backup.bin` 94 项无损恢复原厂。
    2. 撤回 `src/modules/a7r3_native_tab7.c` 的纵横比菜单解锁代码并重编 `prebuilt/demo_native_tab7_ram.so`。
    3. 保留已验证提交的 14-bit BULB (`5b82288`) 与 `tools/deploy_ram.py` 的 `im.elf` PID 偏移兼容修复。

---

## 6. 本地环境与关键路径速查

- **LLVM 工具链**：`D:\Programing\mingw64\bin`
- **固件 `/lib`（链接依赖）**：`D:\TOOLS\sony-a7r3-creative-studio-main\hud-dual-display\extraction\files\lib`
- **固件 `/usr/lib`（逆向分析样本）**：`D:\TOOLS\sony-a7r3-creative-studio-main\hud-dual-display\extraction\files\usr\lib`
- **固件分区提取**：`D:\TOOLS\sony-a7r3-creative-studio-main\hud-dual-display\extraction\fat_files\partition_2\Backup.bin`、`partition_3\av-cam.bin`
- **重编命令**：
  ```powershell
  python tools/build_addon.py --llvm-bin "D:\Programing\mingw64\bin" --fw-lib-dir "D:\TOOLS\sony-a7r3-creative-studio-main\hud-dual-display\extraction\files\lib"
  ```
