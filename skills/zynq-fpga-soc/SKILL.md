---
name: zynq-fpga-soc
description: 开发、移植、排错或交付 Zynq-7000（xc7z）、Zynq UltraScale+ MPSoC 或 Zynq UltraScale+ RFSoC 工程（涵盖 Vivado/Vitis/SDK/PetaLinux/Buildroot、PS/PL 接口、RTL 仿真、时序收敛、FSBL/设备树/驱动、SD/QSPI/eMMC 烧写与上板调试）时使用。
---

# Zynq 系列（7000 ／ MPSoC ／ RFSoC）工程开发规范

覆盖 **Zynq-7000（`xc7z`）**、**Zynq UltraScale+ MPSoC** 与 **Zynq UltraScale+ RFSoC** 的新建、接手、迁移、排错与实板交付（不含 Versal）。历史项目的**检查方法可迁移，具体寄存器参数、固定地址、哈希与通过结论严禁作为默认基线继承**。

## 1 全系列硬件安全红线与停止条件（始终置顶生效）

1. **存储介质写入双重核验**：
   - 写 SD／eMMC／QSPI 前必须枚举并展示目标型号、容量、稳定设备身份、挂载分区与占用情况及写入字节范围，确认当次授权明确覆盖该目标（重插或换卡须重新识别，盘符或读卡器序列号不能单独证明卡身份）。
   - **严禁写入系统盘、身份不明设备或含非目标挂载卷的介质**；写入后刷新并**完整读回校验本轮写入范围**。
2. **不可逆烧写与关键硬件参数禁猜**：
   - **eFuse、AES 密钥、BBRAM、安全启动（Secure Boot）** 写入仅在用户明确要求并确认后果时执行。
   - **严禁猜测 DDR 参数、MIO Bank 电压、启动模式 Strap、FCLK 或 RF 参考时钟**；原理图／手册缺失或资料冲突时立即挂起受影响的配置与上板操作，仅继续安全的离线工作。
3. **排错循环止损与长任务超时**：
   - 同一错误经**两次不同修复仍失败**时停止盲改循环并升级诊断：汇报首错、已试修改、观测证据与剩余假设，取得新的区分性证据后再改（缺工具／权限／观测点直接报阻塞）。
   - 长耗时综合／实现／仿真／采集必须设墙钟上限并轮询真实进度，区分超时、停滞与工具报错，**无新进度依据不得盲目续时**。
4. **严禁伪造时序或仿真通过**：
   - **严禁**放宽时钟约束、滥用 `false_path`／`multicycle`、降级阻断性 DRC、删断言／检查器、篡改黄金参考值或硬编码哈希制造通过。
   - 修正测试须有独立于本次失败的设计或协议依据；**改动验收要求或豁免潜在真实缺陷前，必须先说明影响并获用户同意**。

## 2 器件家族确认与开工基线

1. **先锁定实物与版本基线**：
   - 核对板卡修订、完整 `part` 器件型号、工程所选器件、工具与 IP 小版本（Vivado／SDK／Vitis／PetaLinux 跨版本迁移须**保留原工程**在隔离目录验证，先查官方手册与本机 `help` 核验语法）。
   - 写清用户正式使用入口、输入与预期观测点；开发阶段可用 JTAG 调试，**正式交付须脱离调试器从约定目标入口（如 SD／QSPI 冷启动）复测**。
   - 改单个 I/O 只查该端口原理图引脚、Bank 供电、I/O 标准与有效电平；改 PS 初始化再核对 DDR、MIO 与时钟；已有寄存器满足状态需求时直接复用，确有吞吐／时序要求再下沉 PL，明确**谁配置、谁产数、谁报完成／错误**，首次联通先用一个已知输入核对两端。
2. **按器件家族分流**：
   - **Zynq-7000（`xc7z`）**：涉及启动从本板 PS7 配置追到实际编译的 `ps7_init` 与 FSBL；按下方七步闭环与参考子页执行，核心器件手册 [AMD UG585](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM)。
   - **Zynq UltraScale+ MPSoC ／ RFSoC**：先确认目标核（**APU** vs **RPU**）、多核共享外设／DMA 缓存归属、启动载荷链（PMUFW／CSU／ATF／FSBL／U-Boot）及 RFSoC 转换器 `tile`／PLL 锁定／跨 `tile` 同步，详见 [ultrascale-mpsoc-rfsoc.md](references/ultrascale-mpsoc-rfsoc.md)。

## 3 七步开发闭环与改动联动矩阵

按本次实际改动裁剪无关步骤并注明不适用依据，**严禁跳过受影响门禁**（缺实板时完成离线门禁并如实标未测）：
`1. 固定基线与可执行判据（先定判据再改代码） → 2. RTL 自动仿真与回归 → 3. 综合实现、时序/DRC/CDC 核查与导出 HDF/XSA/bit → 4. FSBL/BSP/DTB/驱动/应用配套重建 → 5. 启动镜像打包与隔离副本坏输入拒绝检查 → 6. 介质写入完整读回与实板冷启动/数据通路验收 → 7. 产物哈希关联交付`

| 本次改动对象 | 修改源头入口 | 必须联动回归范围 |
| --- | --- | --- |
| **仅改 PS 应用／脚本** | 裸机、RTOS 或 Linux 应用源码 | 核对上游接口兼容，复用已匹配软硬件平台重建应用；随镜像交付时核实镜像内副本、自启与持久化已更新 |
| **PL 内部逻辑或外部引脚** | RTL、IP 配置、BD 或重建 BD 的 Tcl（GUI 改动必须回写 Tcl）、对应 XDC | RTL 仿真 → 重新综合实现并查时序／DRC／CDC → 生成 `bit`（确认 XDC 匹配真实顶层端口；内嵌位流的镜像须同步更新副本；软件接口未变可复用原软件） |
| **PS–PL 地址、位宽、IRQ、时钟或 DMA** | BD、IP、PS 配置源及软硬件寄存器说明（含读清／写一清零副作用、DMA 缓存一致性） | 更新交接表、设备树（DTB）或 BSP／驱动并复测时序、依赖该频率的软件参数与数据通路；**同时核对 FSBL 初始化与 PL 加载是否受影响** |
| **PS 的 DDR、MIO 或启动外设** | 原理图依据表与 PS 配置源 | 追到板上实际执行的初始化代码（如 `ps7_init`／FSBL），优先 JTAG 验 DDR，再重走打包与冷启动全链 |
| **Linux 内核、rootfs 或设备树** | 用户层 DTS（如 `system-user.dtsi`）、内核／系统配置、打包脚本 | 软件构建、镜像打包与板上实际加载核验全链，复测受影响驱动与外设 |
| **启动介质变更或分区布局调整** | 启动模式配置、FSBL／加载器与镜像打包脚本 | 先重核原理图引脚／启动模式 Strap、初始化、FSBL／U-Boot 介质支持与真实容量，再走打包、坏输入检查、写入读回、冷启动复位与持久化（不默认只改镜像布局） |

## 4 按任务场景加载参考页

| 任务场景 | 按需读取参考文件 |
| --- | --- |
| UltraScale+ MPSoC（APU／RPU 分工与启动链）、RFSoC（RF-ADC／DAC `tile`、PLL 锁定与同步）及首个信号偏离点排错法 | [ultrascale-mpsoc-rfsoc.md](references/ultrascale-mpsoc-rfsoc.md) |
| Vivado／SDK／Vitis／PetaLinux（2018–2023）版本兼容断点与官方 UG／PG 文档检索 | [doc-urls-and-versions.md](references/doc-urls-and-versions.md) |
| 新增／修改 RTL、编写自检 Testbench、跑 XSim 仿真与综合实现 WNS／WHS 时序核查 | [rtl-simulation-and-timing.md](references/rtl-simulation-and-timing.md) |
| 换板移植、核对原理图引脚／复位极性／AXI CDC、处理 IP 锁定与导出匹配 HDF／XSA | [hardware-migration-and-handoff.md](references/hardware-migration-and-handoff.md) |
| 编译 FSBL（OCM 预算／ABI）、对照反编译 DTB、防 Makefile 旧 XSA 覆盖、排查 PL 未 probe | [fsbl-linux-and-apps.md](references/fsbl-linux-and-apps.md) |
| 规划 Bootgen 启动链、DDR 地址、持久 rootfs 挂载、FAT／MBR 分区几何与只读镜像防写脏 | [boot-image-and-persistence.md](references/boot-image-and-persistence.md) |
| SD／闪存安全写入与完整读回、先监听串口再上电、按最后成功阶段排错与实板五步功能验收 | [media-write-and-boot-debug.md](references/media-write-and-boot-debug.md) |
| 新板 JTAG 分层排错、ILA／VIO 自动抓波、>16 MB QSPI／eMMC、FPGA Manager 热加载、FCLK／IRQ 与 DMA 缓存一致性 | [bringup-jtag-ila-and-dma.md](references/bringup-jtag-ila-and-dma.md) |
| 端到端哈希依赖链、重读真实字节检查器、隔离副本坏输入注入验证与第三方空目录独立复建 | [independent-verify-and-release.md](references/independent-verify-and-release.md) |

## 5 交付门禁

1. **产物哈希与可复现入口**：交付记录写明源码 Commit、工具版本、目标板、构建／启动入口，以及所有交付产物的**路径、字节数与 SHA-256**；改了重建脚本或交付要求从源码重建时，必须用**独立空构建目录**完成构建，并**使用该重建产物复测对应范围**。
2. **分阶段诚实下结论**：验收表逐项区分 **RTL 仿真、综合实现／时序、产物关联、介质写入读回、JTAG 运行、介质冷启动、功能／持久化、稳定性／性能、电气条件**，标注状态（**通过／失败／未测／不适用**）及证据路径。未执行、ILA 应触发未触发、报告陈旧缺失均**不可判通过**；验 LED 等输出须**亮、灭**双向核实；需人工按键／断电／肉眼确认的操作须取得用户反馈后才记为实测。
