# PonWrt AN7581  固件编译

基于开源项目 [`pbs05/ponwrt`](https://github.com/pbs05/ponwrt)，对采用 AN7581 核心的五款机型固件进行云编译。每天从上游源码更新编译，只保留最近 3 次编译成果。

## 机型设备

| 芯片     | 设备                   | OpenWrt 参数             |
| ------ | -------------------- | ---------------------- |
| AN7581 | FiberHome HG5382A    | `fiberhome_hg5382a`    |
| AN7581 | FiberHome HG5582A    | `fiberhome_hg5582a`    |
| AN7581 | FiberHome HG5585F CT | `fiberhome_hg5585f-ct` |
| AN7581 | Nokia XG-040G-MD UBI | `nokia_xg-040g-md-ubi` |
| AN7581 | ZNXT ZN515XG-D       | `znxt_zn515xg-d`       |

配置生成层会先关闭上游 `configs/an7581.config` 中的全部 device，只启用上述 5 个，并逐机生成独立 rootfs 的 `sysupgrade` 与 `recovery.itb` 镜像。HG5582A 与 HG5382A 通刷：上游无 HG5582A 独立 profile，编译期注入复用 `fiberhome_hg5382a` 设备树与镜像定义的别名 profile，仅型号名与输出文件名不同。

## 编译策略

- **调度**：每天北京时间 `00:00`（UTC `16:00`）自动运行。
- **源码**：本仓库只保存配置与脚本；每次构建在 GitHub Actions 云端执行 `git clone --depth 1 -b master https://github.com/pbs05/ponwrt.git`，并运行 `./scripts/feeds update -a && ./scripts/feeds install -a`，始终基于上游最新源码。
- **加速**：优先使用 `/mnt` 大盘；Actions cache + `toolchain-cache` Release 双重工具链缓存；ccache；失败时自动单线程 `make -j1 V=s` 重试并上传诊断日志。
- **保留策略**：每次成功构建发布一个 Release 并上传 Actions Artifacts；`scripts/prune-releases.sh 3` 只保留最近 3 次编译成果，自动清理旧 Release、Artifacts、Workflow Runs 与缓存。`toolchain-cache` 为豁免的工具链缓存，不参与清理。

## 默认主题

- 默认主题 **MaoFan 猫点饭**（`luci-theme-maofan` + `luci-app-maofan` + `maofan-data` + `maofan-stun`），保留设备已装的 `luci-theme-bootstrap`、`luci-theme-design` ；默认 LAN IP `192.168.1.1`，root 密码留空，时区 `Asia/Shanghai`。猫饭主题每次编译均从 [`huladabang/luci-theme-maofan`](https://github.com/huladabang/luci-theme-maofan) `main` 分支全新拉取源码构建。
- 第三方 LuCI 应用对 `luci-theme-bootstrap` 的依赖在编译期替换为 `luci-theme-maofan`，主题包本身仍保留。
- 无线默认配置：国家代码 `US`，5GHz 频宽 `HE160`（160MHz）；仅对固件中存在 5GHz 无线设备的机型生效。
- 菜单调整：保留「系统 → 软件包」（`luci-app-package-manager`），裁剪 `luci-mod-system` 内置的「系统 → 插件」（`admin/system/plugins`）；「网络 → 无线」固定在「网络 → 路由」上面。

## 集成插件

- 集成**动态 DNS**（`luci-app-ddns` + `ddns-scripts`）， **SSR Plus+**（`luci-app-ssr-plus`，含 `xray-core`、`chinadns-ng`、`shadowsocksr-libev`、`GeoData` 等最新二进制组件）， **EasyTier**（`easytier` + `luci-app-easytier`）。
- EasyTier 每次编译会从 `EasyTier/EasyTier` 下载最新 Release 预编译二进制文件。

### PON 配置

PON 驱动与用户态（`kmod-airoha-xpon`、`kmod-airoha-pon-frontend`、`airoha-ponctl`、`airoha-pond`、`airoha-pon-debug`）以及 PON 配置页 `luci-app-pon` / `luci-i18n-pon-zh-cn` 继承上游 `pbs05/ponwrt` 自带源码与 `configs/an7581.config`。

因上游 `immortalwrt/packages` 已移除 `lang/rust/rust-package.mk`，而 PonWrt 已将其内置为 `include/rust-package.mk`，`scripts/gen-config.sh` 仅对 `feeds/pon_userspace` 做构建系统兼容性修正（include 路径、`rust/host`、`libstd-rust` 运行依赖与 cargo 在线拉取锁定 crates），使自带的 Rust PON 用户态包能正常编译。

## 目录结构

```text
.github/workflows/build.yml      # 每日 0 点与手动触发的云编译流程
config/
  profiles.txt                   # 5 个目标机型 profile
  build.config                   # 编译开关、多机型 rootfs、默认 IP
  packages.config                # 插件/主题清单 + 动态 DNS / SSR / EasyTier
  feeds.append                   # 额外公开 feeds（kenzo / small / easytier）
scripts/
  install-easytier-bin.sh        # 每次拉取 EasyTier 官方最新 aarch64 二进制
  gen-config.sh                  # 叠加配置、导入最新猫饭主题、注入 HG5582A 别名 profile、兼容性修正、菜单排序
  menu.py                        # LuCI 二级菜单字数升序 + 指定相对位置覆盖 + 裁剪系统下「插件」
  verify-config.sh               # 机型/插件/PON/主题严格校验
  collect-artifacts.sh           # 收集并校验固件产物
  prune-releases.sh              # 只保留最近 3 次编译成果
files/                           # 注入固件的默认配置（猫饭主题、LAN 等）
custom-packages/                 # EasyTier LuCI 包（不含私有插件）
```

## 刷机提醒

- 刷机前务必备份原厂完整分区（尤其是 `boot`、`eeprom`/`ART`、分区表与校准数据）。
- 社区反馈：烽火 HG5382A 若使用 Winbond W29N02KVSIAF 闪存，直接刷写引导可能存在黑灯风险，刷前请核对闪存型号并准备串口/TTL 救砖手段。
- 首刷建议使用 `recovery.itb` 经救援环境写入，确认正常后再用 `sysupgrade` 升级。
