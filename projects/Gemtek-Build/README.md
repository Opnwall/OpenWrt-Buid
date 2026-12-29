# Gemtek XR1710G / XG2010G 固件自动编译

基于 [naoki66/ImmortalWrt-for-Gemtek-brightspeed](https://github.com/naoki66/ImmortalWrt-for-Gemtek-brightspeed) 的自动编译仓库，**本仓库不存放主仓源码，只保存设备配置、定制包、菜单脚本与工作流；每次编译由 Actions 现拉上游源码并自动构建、校验、发布**。

## 设备与镜像

| 设备 | profile | 种子配置 | 引导方案 |
| --- | --- | --- | --- |
| Gemtek XR1710G | `gemtek_xr1710g` | `configs/xr1710g.config` | 原厂 U-Boot + chainloader（**切勿刷写 UBI 布局**） |
| Gemtek XG2010G | `gemtek_xg2010g-ubi` | `configs/xg2010g.config` | `naoki66/uboot-an758x`（UBI 布局） |

两款设备同为 Airoha AN7581，但分区布局与设备树不兼容，固件不可互刷。

## 定制内容

- **默认主题**：每次编译自动拉取 [huladabang/luci-theme-maofan](https://github.com/huladabang/luci-theme-maofan) 最新 Release（`luci-app-maofan` / `luci-theme-maofan` / `maofan-data` / `maofan-stun`），LuCI 默认进入猫饭主题，其余主题不保留。
- **集成插件**：EasyTier 2.7.2（官方 aarch64 二进制）、ACME 证书（含 DNS-01 与中文语言包）、DDNS、UPnP；两款设备均内置 SSR Plus+、中文语言包、SSR Libev 客户端（ssr-local / ssr-redir）及 Xray 核心，使用 nftables 后端；不再集成 HomeProxy / sing-box。
- **菜单**：两款设备均将防火墙放在网络诊断紧前方；XG2010G 的 ONU 菜单仅保留状态概览和身份设置。
- **默认设置**：管理地址 `192.168.1.1`，`root` 密码为空。

## 目录结构

```
.
├── .github/workflows/build-xr1710g.yml   # XR1710G 独立工作流
├── .github/workflows/build-xg2010g.yml   # XG2010G 独立工作流
├── configs/                             # xr1710g.config / xg2010g.config
├── files/etc/uci-defaults/              # 首次启动默认地址/主题/空密码
├── package/custom/luci-app-easytier/    # EasyTier 2.7.2 LuCI 包（二进制由 CI 下载）
└── scripts/
    ├── install_maofan_release.py        # 拉取猫饭最新 Release 并解包为源码包
    ├── install_easytier.py              # 下载官方 2.7.2 aarch64 二进制并覆盖 feed
    ├── menu.py                          # 菜单裁剪 + 字数升序排序
    ├── customize.py                     # 主题/配置/默认项/菜单统一处理
    └── verify.py                        # FIT 镜像、rootfs 与 manifest 校验
```

## 编译方式

1. **自动编译**：XR1710G 每日北京时间 00:00、XG2010G 每日 00:30 自动同步上游最新代码并编译；推送配置/脚本到本仓库也会触发。
2. **手动编译**：Actions → `Build Gemtek XR1710G Firmware` 或 `Build Gemtek XG2010G Firmware` → `Run workflow`，可指定上游分支/提交、是否启用 ccache、是否发布 Release。
3. **产物**：每个机型的 zip 包含 `*.squashfs-sysupgrade.itb`、`.manifest`、`SHA256SUMS`、最终 `.config`、`menu-plan.json` 与 `verification.txt`。刷机前请执行 `sha256sum -c SHA256SUMS`。

## 编译加速

- 依赖安装使用 Ubuntu 官方源和 `--no-install-recommends`，更新和安装分别限时、失败重试。
- 源码下载使用 16 路并行；保留小型源码文件和 Go 模块元数据。
- 原有下载、Cargo 和 ccache 缓存继续使用，ccache 上限调整为 2 GiB，为工具链缓存留出空间。
- 新增每个机型独立的已安装主机工具/交叉工具链缓存，不缓存目标内核或软件包。键包含上游 tools、toolchain、include、config、scripts、target/linux、Makefile/rules.mk、最终配置、runner 镜像及系统软件包版本；仅忽略配置中的固件版本号和 revision 值。
- 工具链只接受精确命中，没有兼容性降级恢复；命中后验证完成标记，再刷新工具层的汇总时间戳，避免新检出源码的 mtime 引起重复构建。缺失或不匹配的缓存会丢弃并重建；只在成功构建后保存新工具链。
- 新增两机型共用的 Go 主机 SDK 缓存，涵盖 bootstrap、具体版本 SDK、默认入口及其构建完成标记；仅保存已安装 SDK 和必要标记，不保存 bootstrap 源码/中间目标。缓存键核对 Go feed、构建规则、主机配置、系统软件包与 runner 镜像，源码时间戳归一化以避免重复检出引发误重建。命中后验证原生 `go version` 及工具文件；缺失或损坏时正常重建，缓存错误不阻断固件发布。
- 首次运行或工具链相关输入变化时需要建立缓存，后续命中才会省去工具/工具链构建。可用 `enable_ccache=false` 关闭所有构建缓存，并禁用编译器缓存。

本地检查：`python3 -m unittest discover -s tests -v`、`actionlint -shellcheck=''`、`shellcheck scripts/install_build_dependencies.sh`。

## 刷机提醒

- XR1710G 仅支持「原厂 U-Boot 分区 + chainloader」布局，`gemtek_xr1710g-ubi` 镜像暂未完成（缺少 trueKey），不要刷写。
- XG2010G 首次从原厂刷入前必须通过串口确认启动状态并备份原厂 NAND/关键分区，保留 `bootloader`、`uenv`、`dsd` 与 `reserved_bmt`。
