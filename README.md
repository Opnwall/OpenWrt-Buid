# OpenWrt-Buid

五套固件工程独立维护，六个编译入口每天北京时间 00:00 触发（UTC 16:00）。GitHub Actions 繁忙时，实际开工时间可能延后。可以点击下表中的工作流手动运行，也可以在 main 更新对应配置后自动编译。

| 工作流 | 机型或版本 | 发布标签前缀 | 项目目录 |
| --- | --- | --- | --- |
| [TYFZA1](https://github.com/Opnwall/OpenWrt-Buid/actions/workflows/build-tyfza1.yml) | 4GE、2.5G | `tyfza1-` | [配置](projects/Tyfza1-Build) |
| [ZWRT](https://github.com/Opnwall/OpenWrt-Buid/actions/workflows/build-zwrt.yml) | SG350H、F7005MV3、G7615AV5、G7715V5、G7615V1、HX5-FM1Pro | `zwrt-` | [配置](projects/ZWRT-Build) |
| [AN7581](https://github.com/Opnwall/OpenWrt-Buid/actions/workflows/build-an7581.yml) | HG5382A、HG5582A、HG5585F CT、XG-040G-MD UBI、ZN515XG-D | `an7581-` | [配置](projects/AN7581-Build) |
| [GL-BE6500](https://github.com/Opnwall/OpenWrt-Buid/actions/workflows/build-be6500.yml) | GL-BE6500 | `be6500-` | [配置](projects/BE6500-Build) |
| [Gemtek XG2010G](https://github.com/Opnwall/OpenWrt-Buid/actions/workflows/build-xg2010g.yml) | XG2010G | `gemtek-xg2010g-` | [配置](projects/Gemtek-Build) |
| [Gemtek XR1710G](https://github.com/Opnwall/OpenWrt-Buid/actions/workflows/build-xr1710g.yml) | XR1710G | `gemtek-xr1710g-` | [配置](projects/Gemtek-Build) |

## 下载与版本保留

在 [Releases](https://github.com/Opnwall/OpenWrt-Buid/releases) 按机型和前缀查找。ZWRT 六个机型合并发布，TYFZA1 两个版本合并发布，AN7581 五个机型合并发布，Gemtek 两个机型分别发布。刷写前核对机型、闪存布局和镜像校验值。

每条工作流仅保留最近 **3 个正式固件版本**。确认新版本上传成功后，按发布时间清理本系列旧 Release 和对应标签。构建失败、取消或关闭发布不清理。工具链预发布缓存不计入固件版本。Actions 临时产物按各工作流设置到期。

## 维护

根目录 `.github/workflows/` 管理编译和发布，`ci/` 放置公共脚本。项目子目录保留各自的配置、插件、补丁和构建脚本。子目录文档中的旧仓库地址、定时和保留规则仅供追溯，以本页为准。
