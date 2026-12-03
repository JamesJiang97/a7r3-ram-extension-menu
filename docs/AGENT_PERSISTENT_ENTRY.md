# 给 Agent：持久化入口与 SD 卡部署手册

适用分支：`feat/persistent-entry-flash`。写给后续接手的 Agent，目的是在不依赖电脑的情况下，让相机开机后按 EXEC 加载 SD 卡上的插件。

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
| SD 卡 A7R3EXT | `PLUGIN.SO`（143060 B）| sha256 `8a2a3519acc3e50db13d972ee6a599b6cb1a6f2e1426851aec6aa2235a1dba41` |
| SD 卡 A7R3EXT | `DUALHUD.BIN`（2392 B，直方图 payload）| sha256 `9f3218d5231a5b78fa5cfb8976db480b2527e5e919cf2d6ae4ae13b064ec4bc1` |
| SD 卡 A7R3EXT | `TOOLS/`（gen_dual_hud_payload.py、env_config.py、README.txt）| 与仓库内同名文件一致 |

用户已在实机上确认：入口生效，EXEC 后插件从 SD 卡加载，直方图可选。toast 与失败弹窗的状态以用户实测为准。

## 2. 构建产物

```bash
# A7R3PRE.SO（入口库）：src/loader 以 -DA7R3_PRELOAD_MODE=1 编译
tools/build_entry_artifacts.sh preload
# 期望 sha256 01bf55fd1c7b908fd4a2a20d7f7e6fabfb46a7cd05a772093e17e1b956f40560

# PLUGIN.SO（SD 卡插件）：origin/main + tools/patches/camera_plugin_on_origin_main.patch
A7R3_FW_LIB_DIR=/path/to/firmware/lib tools/build_entry_artifacts.sh plugin
# 期望 sha256 8a2a3519acc3e50db13d972ee6a599b6cb1a6f2e1426851aec6aa2235a1dba41
```

- 两个命令都会校验 sha256，不一致即失败。
- `plugin` 需要 `origin/main` 可用（`git fetch` 之后），以及含 `libc-2.11.2.so`、`libdl-2.11.2.so`、`libpthread-2.11.2.so` 的固件 `/lib` 目录。
- 直方图 payload 由 `tools/gen_dual_hud_payload.py --uxc <viewStlrec.uxc>` 生成，输出应为 sha `9f3218d5…`。该工具会校验 uxc 的 SHA-256，不匹配 v3.10 原厂文件时拒绝生成，不能绕过。

**分支基线注意**：本分支的工作树基于 `9a36cae`，比 `origin/main` 旧 6 个提交。相机上当前的插件是「origin/main + 补丁」构建出来的，因此必须用上面的 `plugin` 命令构建，不能直接从本分支的源码树编译（会缺失 gesture、frame mask 等功能）。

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

## 5. 驱动换回大容量存储后放置 PLUGIN.SO 与 DUALHUD.BIN

相机在服务模式下用 `/bin/busybox reboot` 重启后，会以大容量存储（MSC）重新枚举，SD 卡出现在电脑上（卡的卷标通常为 `DSC`，设备 `sdX1`）。这一步只写 SD 卡，不写闪存。

1. 确认卡已挂载，记下挂载点（例如 `/run/media/<用户>/<卷标>`）。
2. 备份卡上原有的 `A7R3EXT/PLUGIN.SO`（如果存在）。
3. 复制两个文件，路径必须完全一致：
   - `A7R3EXT\PLUGIN.SO` ← `build/demo_native_tab7_ram_sd_payload.so`（sha `8a2a3519…`）
   - `A7R3EXT\DUALHUD.BIN` ← `build/dual_hud_payload.bin`（sha `9f3218d5…`）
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
- 本分支基线落后于 `origin/main`（见第 2 节），合并前需要先处理。
- 本文档中的路径和命令基于本机环境验证；换机器时需要重新设置 `A7R3_FW_LIB_DIR` 等环境变量。
