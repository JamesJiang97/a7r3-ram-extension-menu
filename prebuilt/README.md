# 随仓库内置预编译插件 (`prebuilt/`)

本目录随仓库直接附带纯原创、零 Sony 固件字节的预编译产物：

| 文件 | 用途 | 大小 | SHA-256 |
| --- | --- | --- | --- |
| `demo_native_tab7_ram.so` | 第 7 大类拓展菜单主插件（含 Tab 7 Page 3 LUT 控制界面，源码入口 [`src/entries/demo_native_tab7.c`](../src/entries/demo_native_tab7.c)） | `160,180 bytes` | `813936da465c60397cfed96131be63356f843b7847d028474bc81f01c5571354` |
| `a7r3_fl4.ko` | 纯 RAM 4 管线自定义 LUT 内核模块（挂载于 `av-cam.bin` 色彩矩阵/系数/3D 网格/Gamma 管线，仅运行期生效） | `17,408 bytes` | `aed986988b4fd487b8b9fd8af18e6c48c2698dce420d9b6f07c700f4c48ab4d6` |
| `a7r3_lut_probe.ko` | Stage 1 只读内核地址/指令指纹校验探针（验证 6/6 点位匹配后自动 `rmmod`） | `3,856 bytes` | `5b1e86873c28c1be5c9f8bdb2e87dcfa4bb13c8a154fd27627473921cd49fdff` |

## 合规与使用说明

1. **零专有资产**：以上 `.so` 与 `.ko` 均由本仓库基于 GPL-3.0 协议编写的原创 C/汇编源码 freestanding 交叉编译生成，内部**不包含任何** Sony 固件二进制、系统字库或布局资产（水平仪+直方图同显载荷在运行时从用户自己的相机按需提取至 `/tmp_bt/dual_hud_payload.bin`）。
2. **开箱即用**：普通用户直接双击根目录 `一键注入拓展菜单.bat` 时，如果本地 `build/demo_native_tab7_ram.so` 不存在，工具会自动直接使用 `prebuilt/demo_native_tab7_ram.so` 完成纯 RAM 注入——**无需联网拉取 `.so`，也无需安装 LLVM**；运行 `python tools/deploy_ram.py probe-lut` 或 `deploy --with-lut` 时同理会自动回退使用 `prebuilt/*.ko`。
3. **开发者重新编译**：如修改过 `src/` 源码，运行 `python tools/a7r3_addon_console.py build`（或 `python tools/build_lut_kmod.py`）会生成新的 `build/` 产物；当 `build/` 下存在对应产物时将优先使用本地编译版。
