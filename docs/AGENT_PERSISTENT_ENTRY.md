# 给 Agent：持久化入口与 SD 卡部署手册

适用分支：`feat/persistent-entry-flash`。写给后续接手的 Agent，目的是在不依赖电脑的情况下，让相机开机后按 EXEC 加载 SD 卡上的插件。

## 测试声明

- **测试设备**：单台 Sony α7R III（ILCE-7RM3），固件 v3.10；主机为 Ubuntu Linux，通过 USB Service Mode（pmca）与相机通信。没有在其他机型或其他固件版本上测试。
- **2026-12-04 实机测试（本次提交的代码）**：
  - 在 RAM 中注入插件后，LUT 能从 SD 卡 `LUT\default-18.bin` 载入 18 组风格（`SDK_LUT_LOADED`，`SDK_LUT_READY=0x10012`）。
  - 正常开机后按 EXEC，从 SD 卡加载插件：`SDK_DUAL_PAYLOAD=SD`、`SDK_KMOD=FL4_OK`、`SDK_LUT_LOADED`、`SDK_TOAST_SHOWN` 均出现。
  - 日志来自 `/tmp_bt/addon.log`，经服务模式读取。
- **主机测试（无需相机）**：`tools/test_plugin/test_kmod_host.c`（内核模块加载门控 13 个场景）、`test_toast_host.c`、`test_dual_payload_host.c` 均通过，使用 ASan/UBSan 构建。
- **未测试**：
  - 失败弹窗（未实现）。
  - 其他固件版本、其他机型。
  - 长时间运行的稳定性，以及多次开关机后的表现。
  - 内核模块在相机异常状态下的行为（内核 oops 可能导致相机重启）。
  - 本次提交期间没有重新执行 nflasha10 入口的写入或读回；入口的状态以第 1 节的记录为准，那是之前的实测结果。
- 以上结论只适用于上述测试设备和固件，不能推广到其他环境。

## 免责声明

- 本项目是个人研究代码，与 Sony 没有任何关联，也未获得 Sony 的授权或认可。
- 本项目会修改相机运行时的内存，并加载内核模块，可能导致相机死机、反复重启、功能异常或数据丢失，也可能影响保修或违反设备的使用条款。
- 仓库不包含 Sony 固件。直方图等依赖原厂文件的数据需要用户从**自己的相机**生成，不要分享原厂文件。
- 使用者需自行承担全部风险。作者和贡献者不对任何损失负责，也不保证代码适用于任何特定用途。
- 请只在自己拥有且有权修改的设备上使用，并遵守当地法律和相关许可条款。

## 0. 硬规则（先读）

- 本分支允许闪存写入，但**每一条写入命令都必须有用户在当前对话中的明确批准**。「路线已选择」「计划已确认」不等于批准。
- 写入前必须先做只读侦察、完整读回备份（记录 hash），写入后必须读回校验，并且每个写入步骤都有单条命令的回滚方案。依据：`CLAUDE.md` 的闪存规则。
- 绝不写入 bootloader、校准、证书、镜头、Backup/NVRAM 区域。
- 不要自动写入，不要把任何写入放进 `one-click` / `deploy`。
- 不要改动 nflasha5 头部：它目前保持全零（冷启动状态）。重写头部需要单独批准。
- 只做 RAM 测试（`ram` 阶段）不写闪存；它需要的是另一种批准，不要混用。
- 不要把 `viewStlrec.uxc`（原厂固件数据）放进 SD 卡或提交进仓库。
- `build/`、`firmware/`、`*.local.h` 已被 gitignore，不要提交。

## 1. 当前状态（2026-12-04 截止）

| 位置 | 内容 | 校验值 |
|---|---|---|
| 相机 nflasha10（/etc，vfat）| `/etc/ld.so.preload`（16 B，内容 `/etc/A7R3PRE.SO\n`）| 已通过读回校验 |
| 相机 nflasha10（/etc）| `/etc/A7R3PRE.SO`（12808 B）| md5 `ec8eda0e7ce8c877f108d39e8b1485cc` |
| 相机 nflasha5 | WBI 头部 64 B 全零（冷启动，不重建快照）| 保持不动 |
| SD 卡 A7R3EXT | `PLUGIN.SO`（165848 B，含 kmod 加载）| sha256 `c3e5f2f5e5bd5804c165a74d3574c1badcfe0455e1d495c81c262cf5558b6f67` |
| SD 卡 A7R3EXT | `LUT_PRB.KO`（3856 B，只读探针）| sha256 `5b1e86873c28c1be5c9f8bdb2e87dcfa4bb13c8a154fd27627473921cd49fdff` |
| SD 卡 A7R3EXT | `FL4.KO`（17408 B，LUT 内核模块）| sha256 `aed986988b4fd487b8b9fd8af18e6c48c2698dce420d9b6f07c700f4c48ab4d6` |
| SD 卡 A7R3EXT | `DUALHUD.BIN`（2392 B，直方图 payload）| sha256 `9f3218d5231a5b78fa5cfb8976db480b2527e5e919cf2d6ae4ae13b064ec4bc1` |
| SD 卡根目录 | `LUT\default-18.bin`（38832 B，ZVLOOK01，18 组内置风格包）| sha256 `10324993f97fbacf9772739eb8afb8ac84bbd7f244bb5510ac8b588d3d13484f` |
| SD 卡 A7R3EXT | `TOOLS/`（gen_dual_hud_payload.py、env_config.py、README.txt）| 与仓库内同名文件一致 |

用户已在实机上确认：入口生效，EXEC 后插件从 SD 卡加载，直方图可选。2026-12-04 实测：正常开机后按 EXEC，日志依次为 `SDK_DUAL_PAYLOAD=SD`、`SDK_KMOD=FL4_OK`、`SDK_LUT_LOADED`、`SDK_LUT_READY=0x10012`（18 组风格，全部来自卡上 `LUT\default-18.bin`），`SDK_TOAST_SHOWN`。失败弹窗仍未实现。

## 2. 构建产物

```bash
# A7R3PRE.SO（入口库）：src/loader 以 -DA7R3_PRELOAD_MODE=1 编译
tools/build_entry_artifacts.sh preload
# 期望 sha256 01bf55fd1c7b908fd4a2a20d7f7e6fabfb46a7cd05a772093e17e1b956f40560

# PLUGIN.SO（SD 卡插件）：直接从本分支的 src/ 编译（已合并 origin/main，含 LUT、gesture、frame mask）
A7R3_FW_LIB_DIR=/path/to/firmware/lib tools/build_entry_artifacts.sh plugin
# 本地构建 sha256 c3e5f2f5e5bd5804c165a74d3574c1badcfe0455e1d495c81c262cf5558b6f67（含 ko 加载模块，编译结果可复现）
```

- `preload` 会校验 sha256，不一致即失败。`plugin` 只打印 sha，需要与上面的值比对。
- `plugin` 需要含 `libc-2.11.2.so`、`libdl-2.11.2.so`、`libpthread-2.11.2.so` 的固件 `/lib` 目录。
- 直方图 payload 由 `tools/gen_dual_hud_payload.py --uxc <viewStlrec.uxc>` 生成，输出应为 sha `9f3218d5…`。该工具会校验 uxc 的 SHA-256，不匹配 v3.10 原厂文件时拒绝生成，不能绕过。
- 卡上的 `A7R3EXT\PLUGIN.SO` 已在 2026-12-04 替换为上面的新构建（sha `c3e5f2f5…`），修复前的版本（sha `47b1d621…`，LUT 扫描无法访问卡上目录）备份于 `build/card_backup/PLUGIN_before_lut_abi_fix_sha47b1d621.so`。

## 3. 在 nflasha10 固化入口（分阶段，每阶段需单独批准）

入口由 `tools/camera_dump/preload_write.py` 执行。它只允许白名单内的命令，写入后做 md5 读回。阶段必须按顺序执行，每个写入阶段前都要重新做只读检查。

**前置条件**
- 相机处于服务模式，USB 已连接，电池装好。
- 用户明确批准本次要执行的阶段（例如「批准 lib 阶段」）。

**步骤**

1. **只读检查**（不写闪存）。确认现状：
   ```bash
   # 通过 preload_write.py 的 open_service_session 发送，或服务终端手动执行
   /bin/busybox ls -l /etc/ld.so.preload /etc/A7R3PRE.SO
   /bin/busybox md5sum /etc/A7R3PRE.SO
   ```
   若两个文件都已存在且 md5 为 `ec8eda0e…`，入口已经固化，不需要重复写入。

2. **完整读回备份**（需批准，仅上传到 /tmp_bt 即 RAM，不写闪存）：
   ```bash
   python3 -I tools/camera_dump/nf10_backup.py live --approved-camera-upload --out build/camera_dump
   ```
   输出 `nflasha10_live_<时间>.bin` 与 json。备份的 md5 必须与设备读前、读后的 md5 一致，且所有块 CRC 通过。没有这份备份，不做任何写入。

3. **RAM 测试**（不写闪存）：
   ```bash
   python3 -I tools/camera_dump/preload_write.py ram --approved-stage
   ```
   期望输出 `ram_md5_ok: True` 与 `PRELOAD_OK`。

4. **lib 阶段**（**闪存写入，需批准**）：创建 `/etc/A7R3PRE.SO`。此时 ld.so 尚未读取它，对进程没有影响。
   ```bash
   python3 -I tools/camera_dump/preload_write.py lib --approved-stage
   ```
   期望 `etc_lib_md5_ok: True`，md5 为 `ec8eda0e…`。

5. **activate 阶段**（**闪存写入，需批准**）：创建 `/etc/ld.so.preload`。之后每个**新**动态进程都会加载入口库，立即生效。
   ```bash
   python3 -I tools/camera_dump/preload_write.py activate --approved-stage
   ```
   期望 `etc_pre_md5_ok: True`，之后的探测命令能正常输出。

6. **冷启动**（需批准）：已运行的 im.elf 不会加载 preload，只有冷启动后的新 im.elf 才会加载。在服务模式下执行 `/bin/busybox reboot`，然后检查：
   ```bash
   # 找到 im.elf 的 PID，确认其 maps 中包含 A7R3PRE.SO
   /bin/busybox grep A7R3PRE /proc/<im.elf 的 PID>/maps
   ```
   冷启动后 nflasha5 头部必须仍为全零（若被改成有效头部，热启动会跳过 ld.so.preload，入口失效）。

**风险**
- activate 之后，任何新进程都会加载入口库。若库在非 im.elf 进程中出错，busybox 和服务 shell 可能死掉，相机可能重启（实测内核 cmdline 含 `exception.reboot=1`）。
- 回滚需要一个可用的 shell，必须在 activate 之前确认服务终端可用。
- 入口库的 poller 只在 im.elf 中工作（constructor 检查 comm == im.elf 且 `/etc/a7r3_off` 不存在）。
- Pico 救援路线的 nflasha10 覆盖在工具链中有设计，但在本相机上未实际验证。

## 4. 回滚（restore，需单独批准）

```bash
python3 -I tools/camera_dump/preload_write.py restore --approved-stage
```

它只执行一条命令：`busybox rm -f /etc/ld.so.preload /etc/A7R3PRE.SO`。这是闪存写入，需要自己的批准。回滚后：
- 新进程不再加载入口库；
- 已运行的 im.elf 仍带着入口库，需要冷启动才会完全还原；
- 文件系统残留的数据块不会被清零（`rm` 不擦除数据），这是可接受的。

## 4.5 内核模块（a7r3_fl4.ko）加载，从 SD 卡进行

LUT 功能依赖内核模块 `a7r3_fl4.ko`。插件在 EXEC 之后、LUT 安装之前调用 `a7r3_kmod_ensure_fl4()`（`src/modules/a7r3_kmod.c`），流程如下，全部失败即关闭（fail closed）：

1. `/proc/modules` 已有 `a7r3_fl4`：直接返回，日志 `SDK_KMOD=ALREADY`。
2. 从卡上读取 `A7R3EXT\LUT_PRB.KO`（只读探针），校验 ARM32 ET_REL，然后 `init_module`。
3. 读取内核日志，只看最后一次探针运行（从 `a7r3_lut_probe: syms` 开始）：必须有 `verified 6/6 sites`，且不能有 `MISMATCH` 或 `unreadable`。否则日志 `SDK_KMOD=PROBE_FAIL`。
4. 无论结果如何，都用 `delete_module` 卸载探针。
5. 读取 `A7R3EXT\FL4.KO`，校验后 `init_module`，确认 `/proc/modules` 中出现 `a7r3_fl4`，日志 `SDK_KMOD=FL4_OK`。

其它日志：`SDK_KMOD=NO_PROBE`、`NO_FL4`、`FL4_MISSING`，以及 `SDK_KMOD_PROBE_RC=` / `SDK_KMOD_FL4_RC=`（返回码的相反数）。

**卡上需要的文件**

| 卡上路径 | 来源 | sha256 |
|---|---|---|
| `A7R3EXT\LUT_PRB.KO` | `prebuilt/a7r3_lut_probe.ko`（3856 B）| `5b1e86873c28c1be5c9f8bdb2e87dcfa4bb13c8a154fd27627473921cd49fdff` |
| `A7R3EXT\FL4.KO` | `prebuilt/a7r3_fl4.ko`（17408 B）| `aed986988b4fd487b8b9fd8af18e6c48c2698dce420d9b6f07c700f4c48ab4d6` |

**性质与风险**
- 这是内核代码，不是用户态库。出错可能导致内核 oops，相机会重启（cmdline 中 `exception.reboot=1`）。
- 不写闪存。模块只在本次开机生效，重启后丢失；每次开机都要重新 EXEC 加载。
- 需要 `CAP_SYS_MODULE`。im.elf 以 root 运行、能力完整，但这一点在本相机上未验证。
- av-cam 的 hook 地址只对固件 v3.10 有效（基址 `0x635c6000`）。
- 模块的 vermagic 是 `3.0.27_nl-rt106+ SMP preempt mod_unload ARMv7`，与相机内核一致。
- 本流程未在相机上实测。主机测试 `tools/test_plugin/test_kmod_host.c` 覆盖了门控的全部分支（13 个场景，并验证了 3 个变异都会被检测到）。

**不要把 `.ko` 加进开机入口**（`/etc/A7R3PRE.SO`）。那样需要修改入口库，即闪存写入，需要单独批准。当前方案只在 EXEC 之后加载。

## 5. 驱动换回大容量存储后放置 PLUGIN.SO 与 DUALHUD.BIN

相机在服务模式下用 `/bin/busybox reboot` 重启后，会以大容量存储（MSC）重新枚举，SD 卡出现在电脑上（卡的卷标通常为 `DSC`，设备 `sdX1`）。这一步只写 SD 卡，不写闪存。

1. 确认卡已挂载，记下挂载点（例如 `/run/media/<用户>/<卷标>`）。
2. 备份卡上原有的 `A7R3EXT/PLUGIN.SO`（如果存在）。
3. 复制两个文件，路径必须完全一致：
   - `A7R3EXT\PLUGIN.SO` ← `build/demo_native_tab7_ram_sd_payload.so`（sha `c3e5f2f5…`）
   - `A7R3EXT\DUALHUD.BIN` ← `build/dual_hud_payload.bin`（sha `9f3218d5…`）
   - `A7R3EXT\LUT_PRB.KO` 与 `A7R3EXT\FL4.KO` ← `prebuilt/`，见第 4.5 节（LUT 需要）
   - `LUT\default-18.bin` ← `prebuilt/default-18.bin`（sha `10324993…`，完整 LUT 风格包；插件会扫描卡上 `LUT\` 与 `ZVC\` 目录中第一个有效的 `.bin`）
   - 可选：`A7R3EXT\TOOLS\` ← `build/card_stage/A7R3EXT/TOOLS/`（只放工具，不放 uxc）
4. 复制后逐个计算 sha256，与上表比对。
5. `sync`，然后卸载卡（Linux 下 `udisksctl unmount -b /dev/sdX1`）。
6. 正常开机（重启或断电再上电），按一次 EXEC。

加载器会在所有已挂载的 mmc 盘符（A 至 Z）中查找第一个含 `A7R3EXT\PLUGIN.SO` 的卡，所以盘符不必固定为 A。直方图 payload 的查找顺序是：先 `/tmp_bt/dual_hud_payload.bin`（电脑部署时上传，每次开机丢失），找不到再查卡上的 `A7R3EXT\DUALHUD.BIN`。

## 6. 验证与日志标记

- 直方图：EXEC 后直方图行可选即表示 payload 已加载（来源见日志）。
- 日志标记（写入 `/tmp_bt/addon.log`，需电脑经服务模式读取）：
  - `SDK_DUAL_PAYLOAD=TMP` 表示从 /tmp_bt 加载；
  - `SDK_DUAL_PAYLOAD=SD` 表示从 SD 卡加载；
  - `SDK_DUAL_PAYLOAD=NONE` 表示两处都没有，直方图保持灰色。
- toast：插件安装成功后显示 `EXT LOADED`，日志标记 `SDK_TOAST_SHOWN`。
- 本地测试：
  ```bash
  cc -std=gnu99 -Wall -Wextra -Werror -O1 -g -fsanitize=address,undefined -I src -I src/core -I src/modules \
     tools/test_plugin/test_dual_payload_host.c -o build/test_dual_payload_host && ./build/test_dual_payload_host
  ```

## 7. 已知未完成项

- 失败弹窗未实现：需要修改加载器（闪存变更，需批准）。
- 插件 SD 文件没有 hash 锁定，当前只靠 ELF 检查和卡内路径。
- 直方图 payload 只在插件安装时读一次，所以每次开机都要按一次 EXEC。
- 本文档中的路径和命令基于本机环境验证；换机器时需要重新设置 `A7R3_FW_LIB_DIR` 等环境变量。
