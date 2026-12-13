# Vivado ／ Vitis ／ PetaLinux 版本兼容断点与官方文档 URL 索引

## 1 检索与本机核验门禁

1. **先锁定真实版本**：固定工程实际使用的 Vivado、SDK／Vitis、PetaLinux 版本与安装路径、宿主 OS、目标 `part`、IP VLNV／版本号，**严禁按年份盲猜 IP 参数或 Tcl 选项**。
2. **按 Release 查官方原文**：按对应工具 Release 或器件／IP Revision 查阅原文、修订历史与 Known Issues；直链跳新版或失效时，以「文档编号 + 版本号 + 主题」在 [AMD 文档站](https://docs.amd.com/) 重检（相邻版本仅作线索，不自动替代）。
3. **本机 `help` 实跑核验**：生成构建／仿真／调试命令前，先用本机工具 `-help`／Tcl `help`／对象属性查询核实当前版本真实 API，再以最小脚本试跑并记录版本出处。**URL 可打开 ≠ 正文已核实 ≠ 本机兼容通过**；缺语法证据时直接报缺项，不凭记忆硬编。

## 2 2018–2023 五大必查版本断点

1. **SDK → Vitis（2019.2 分水岭）**：`2019.2` 前为 XSDK + `.hdf`，`2019.2` 起为 Vitis + `.xsa`；跨此断点迁移必须重建 Platform／BSP 并完整回归，**严禁改文件扩展名冒充转换**（参考 [UG1393 Platform Types](https://docs.amd.com/r/2023.2-English/ug1393-vitis-application-acceleration/Platform-Types)）。
2. **Vitis Classic vs Unified（2023.2 分水岭）**：先确认使用 Classic（XSCT／Workspace）还是 Unified（SDT／Python CLI），两套工作区与脚本 API 不可混套（参考 [UG1400 Launch Options](https://docs.amd.com/r/2023.2-English/ug1400-vitis-embedded/Vitis-Unified-IDE-Launch-Options)）。
3. **PetaLinux 版本强绑定**：默认严格配套同 Release 导出的硬件描述，核对该版宿主 Linux 发行版支持表、BSP、内核／U-Boot／Yocto 版本与升级说明；**跨版本仅走官方明确支持路径并独立实测验证**（严禁把新版宿主 OS 支持表套给旧版 PetaLinux，参考 [UG1144 2023.2](https://docs.amd.com/r/2023.2-English/ug1144-petalinux-tools-reference-guide)）。
4. **IP 锁定与升级**：先查锁定原因、许可证、输出产品与 Change Log；保留旧工程副本后再决定匹配原版工具或隔离升级重建，**严禁无审查批量执行 `upgrade_ip`**（查 `UG896` 与对应 `PG`）。
5. **XSim ／ Tcl 兼容**：核对该版 SystemVerilog／SVA／DPI／VIP、加密 IP 模型与仿真库支持，每次跨版重建匹配的 simulation snapshot，**所有版本须本机实际跑通后才标已验证**。

## 3 按 Vivado Release 直达核心手册（UG835 ／ UG900 ／ UG994）

| Release | Tcl 命令（UG835） | 逻辑仿真（UG900） | BD ／ IP Integrator（UG994） |
| --- | --- | --- | --- |
| **2018.3** | [UG835](https://docs.amd.com/v/u/2018.3-English/ug835-vivado-tcl-commands) | [UG900](https://docs.amd.com/v/u/2018.3-English/ug900-vivado-logic-simulation) | [UG994](https://docs.amd.com/v/u/2018.3-English/ug994-vivado-ip-subsystems) |
| **2019.2** | [UG835](https://docs.amd.com/v/u/2019.2-English/ug835-vivado-tcl-commands) | [UG900](https://docs.amd.com/v/u/2019.2-English/ug900-vivado-logic-simulation) | [UG994](https://docs.amd.com/v/u/2019.2-English/ug994-vivado-ip-subsystems) |
| **2020.2** | [UG835](https://docs.amd.com/r/2020.2-English/ug835-vivado-tcl-commands) | [UG900](https://docs.amd.com/r/2020.2-English/ug900-vivado-logic-simulation) | [UG994](https://docs.amd.com/r/2020.2-English/ug994-vivado-ip-subsystems) |
| **2021.1** | [UG835](https://docs.amd.com/r/2021.1-English/ug835-vivado-tcl-commands) | [UG900](https://docs.amd.com/r/2021.1-English/ug900-vivado-logic-simulation) | [UG994](https://docs.amd.com/r/2021.1-English/ug994-vivado-ip-subsystems) |
| **2022.2** | [UG835](https://docs.amd.com/r/2022.2-English/ug835-vivado-tcl-commands) | [UG900](https://docs.amd.com/r/2022.2-English/ug900-vivado-logic-simulation) | [UG994](https://docs.amd.com/r/2022.2-English/ug994-vivado-ip-subsystems) |
| **2023.2** | [UG835](https://docs.amd.com/r/2023.2-English/ug835-vivado-tcl-commands) | [UG900](https://docs.amd.com/r/2023.2-English/ug900-vivado-logic-simulation) | [UG994](https://docs.amd.com/r/2023.2-English/ug994-vivado-ip-subsystems) |

## 4 按主题检索常用手册编号

> 下列工具手册链接以 `2021.1` 为示例入口，查阅时切至工程实际版本；器件 TRM／数据手册看最新 Revision，IP 指南看工程实际 IP 版本。

- **Tcl 脚本与对象属性**：[UG894 Tcl Scripting](https://docs.amd.com/r/2021.1-English/ug894-vivado-tcl-scripting) · [UG912 Vivado Properties](https://docs.amd.com/v/u/2021.1-English/ug912-vivado-properties)
- **综合、约束、实现与时序／CDC**：[UG901 Synthesis](https://docs.amd.com/v/u/2021.1-English/ug901-vivado-synthesis) · [UG903 Constraints](https://docs.amd.com/v/u/2021.1-English/ug903-vivado-using-constraints) · [UG904 Implementation](https://docs.amd.com/r/2021.1-English/ug904-vivado-implementation) · [UG906 Timing & CDC](https://docs.amd.com/r/2021.1-English/ug906-vivado-design-analysis) · `UG949`（UltraFast 设计方法论）
- **在线调试与 Zynq-7000 器件／启动**：[UG908 Programming & Debugging](https://docs.amd.com/r/2021.1-English/ug908-vivado-programming-debugging) · [UG585 Zynq-7000 TRM](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM) · [UG821 Zynq-7000 SW Dev](https://docs.amd.com/r/en-US/ug821-zynq-7000-swdev/Overview)
- **DMA ／ VDMA 与常用 IP**：[PG021 AXI DMA](https://docs.amd.com/r/en-US/pg021_axi_dma/Overview) · [PG020 AXI VDMA](https://docs.amd.com/r/en-US/pg020_axi_vdma/Overview) · `PG082`（PS7）· [PG164 Processor System Reset](https://docs.amd.com/v/u/en-US/pg164-proc-sys-reset) · `PG059`（AXI Interconnect）· `PG247`（SmartConnect）
- **板级电气、打包与嵌入式系统**：`UG933`（Zynq-7000 PCB 指南）· `DS190`/`DS187`/`DS191`（选型与 AC/DC 电气特性）· `UG898`（嵌入式硬件设计）· `UG896`（IP 设计）· `UG1165`（Zynq 嵌入式教程）· `UG1400`（Vitis 嵌入式）· `UG1283`（Bootgen）· `UG1144`（PetaLinux）
- **文档备份与历史证据边界**：仓库内只保留官方 URL 索引，不塞入静态手册大附件；用户明确要求离线归档某手册时，须按版本留存并记录 `source_url`、`document_id`、`release_or_revision`、`retrieved_at`、`sha256` 与同步日期，转换后的 Markdown 不冒充无损官方权威原文，**离线备份不得静默覆盖现行规则**。历史 `7010 / Linux / Buildroot` 仅检查方法可迁移（裸机／RTOS、PetaLinux、QSPI 无原项目实板结论可继承），官方依据与本轮实测结论严格分开记录。
