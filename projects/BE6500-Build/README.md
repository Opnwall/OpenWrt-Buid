# GL-BE6500 OpenWrt 云编译

此仓库使用 GitHub Actions 编译 GL.iNet GL-BE6500 固件。

- 每周五北京时间 00:00 自动编译并发布 Release。
- 基于 JiaY-shi/openwrt 的 `flint3e-support` 分支，目标为 `qualcommbe/ipq53xx`。OpenWrt 主源码与官方 feeds 使用已验证的固定提交；SSR 插件（`fw876/helloworld`）和猫饭主题（`huladabang/luci-theme-maofan`）不锁定版本，每次自动编译拉取最新 HEAD，实际提交记录在发布包的 `feed-revisions.txt` 中。
- 包含 IPv4 FullCone、Cloudflare DDNS、SSR 插件（`luci-app-ssr-plus`）、猫饭主题与系统原生 `bootstrap` 主题（可在“系统 → 主题”切换），以及原构建应用。
- 默认主题为猫饭（MaoFan）原版，默认语言为简体中文。
- 初次启动的 LAN 地址为 `192.168.1.1`，用户名为 `root`，初始密码为空。首次登录可在“系统 → 管理权”设置密码。
- 默认无线配置为 2.4G `EHT20`、5G `EHT160`（BE 模式 160MHz），并显式设置 `country 'US'` 以允许 hostapd 在 160MHz 跨越的 DFS 信道上启动；开机后 5G 需完成约 60 秒 DFS CAC 才会启用，期间发射功率显示为 0 dBm 属正常现象。若所在地区不允许 160MHz/DFS，请在“网络 → 无线”中改为 `EHT80` 或调整国家码。

## 产物

`factory.bin` 用于 GL-BE6500 的 U-Boot 恢复，`sysupgrade.bin` 用于匹配机型的 OpenWrt 升级。发布包同时提供 SHA256、实际编译配置、软件包清单及 FIT/UBI 校验结果。每次编译的 Release 说明由 `scripts/generate-release-notes.py` 根据本次构建产物自动生成，包含固件版本、内核版本、源码 Feed 提交与完整软件包清单。刷机前先备份配置，并在设备运行 `sysupgrade -T` 检查升级镜像。

## 构建文件

`configs/` 保存设备配置和源码锁定版本，`overlay/` 保存覆盖文件和软件包，`scripts/build.sh` 执行下载、编译与镜像检查，`scripts/generate-release-notes.py` 生成 Release 说明。FullCone 相关移植来自 ImmortalWrt 提交 `fd1d588c866204832bd7dbefd1c22add17128454`。
