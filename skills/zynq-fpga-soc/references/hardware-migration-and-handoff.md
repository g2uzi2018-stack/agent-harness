# 硬件迁移、Block Design ／ XDC 核查与硬件交接（HDF ／ XSA）

## 1 板级参数来源表（防参考工程误导）

1. **四源区分建表**：为完整 `part`（含封装与速度等级）、板卡修订、DDR（颗粒型号／位宽／电压／频率）、MIO Bank 电压与引脚分配建立来源表，明确标出每项出自**本板原理图、实物实测、参考工程还是开发约定**。
2. **禁止凭名称推定实物**：参考板名称、目录名、旧驱动名及参考包内的旧 `.hdf`/`.xsa` 均不自动代表当前实物硬件；PS 迁移须输入真实 DDR／外部晶振参数由当前工具重算派生频率，**工具计算频率、Linux／软件读回频率与示波器／硬件实测分别记录**。

## 2 Block Design、引脚、复位与 CDC 八项必查

1. **源文件唯一与跨版隔离**：固定 RTL、BD／PS 重建 Tcl、XDC 与 IP 来源（GUI 改 BD 必须同步回写重建 Tcl）；跨版本迁移保留原工程在空输出目录重生成，**严禁用旧 DCP 或缓存掩盖 IP 不兼容**。
2. **逐端口引脚与电气属性**：核对 `PACKAGE_PIN`、Bank 供电电压、`IOSTANDARD`、片内端接、方向及 `DRIVE`/`SLEW`；彻底清理当前板不存在的参考板遗留端口，只开实际用到的 PS 外设。
3. **PL 外设软硬件交接表**：记录基址与范围、IP／寄存器版本、时钟与复位源、IRQ 号与触发极性、DMA 通道方向、DDR HP／ACP 端口连接及驱动 `compatible`，作为 BSP／DTB 的唯一权威输入。
4. **真实时钟与 I/O 约束**：完整定义主输入时钟、衍生时钟及外部接口 I/O delay（与实际运行频率一致）。
5. **复位极性与同步释放域**：核对 `FCLK_RESET0_N` 等复位源有效极性、`proc_sys_reset`（[PG164](https://docs.amd.com/v/u/en-US/pg164-proc-sys-reset)）的 `slowest_sync_clk` 归属时钟域及 DCM／PLL `dcm_locked` 条件，确保 AXI 互联与外设复位按对应时钟域同步释放（不靠盲目“删 IP 重建”碰运气）。
6. **AXI 跨时钟域（CDC）**：核对每个 AXI 主从口所属时钟；异步跨域选用合规 AXI Clock Converter，单比特控制、握手脉冲与多比特总线分别采用合规同步器结构，保存 `report_cdc` 与 `report_clock_interaction` 证据。
7. **FCLK 请求值与实际分频回读**：回读工具实际生成的 PLL 分频频率（可能与请求整数值存在偏差），同步核对 XDC 时序周期与软件侧波特率／采样率计算。
8. **地址窗口与真实综合顶层**：确认各从设备地址段非零、无重叠且落在主端口可达地址空间内；核对 BD Wrapper、工程综合顶层及 `DDR`/`FIXED_IO` 顶层导出，**严防“改了 BD 却综合了旧顶层文件”**。注意：无官方 board 文件时直接按原理图配 DDR／MIO；BD Validate 与 DRC 通过**不证明 DDR 电气与参数稳定**，必须上板跑有地址覆盖的 DDR 读写测试。

## 3 硬件导出联动与高频症状速查

1. **匹配导出与哈希绑定**：从全部时序／DRC 门禁通过的实现导出 `.hdf` 或 `.xsa`，核对 `part`、`ps7_init` 与内嵌 `bit`（若打包内嵌）跟独立交付 `bit` 的哈希绑定；仅改应用／网络时不重跑 Vivado，改 DDR／MIO／时钟或 PS–PL 地址／IRQ／DMA 时必须按主 Skill 联动矩阵重走下游软件链（详见 [fsbl-linux-and-apps.md](fsbl-linux-and-apps.md)）。

| 典型症状 | 首选排查动作 |
| --- | --- |
| **外设无响应，但 BD Validate／DRC 全部干净** | 查 FCLK 是否实际开启输出、复位极性是否接反或一直处于复位态，再查基址与协议 |
| **`check_timing` 存在 `unconstrained_internal_endpoints`** | 补齐缺失主时钟／生成时钟与外部 I/O 约束后重跑实现（未补齐前的 WNS 正值无效） |
| **Setup 通过但 Hold 违例（WHS < 0）** | 查时钟树偏斜（skew）与非法门控／分频时钟，按正规时钟资源与实现策略修复 |
| **报 Unsafe CDC** | 定位跨域路径补齐合规同步电路与作用域约束，严禁直接一条全局异步 `false_path` 盖过 |
| **`FIXED_IO` ／ DDR 端口报错** | 核对 PS7／MPSoC IP 外部接口自动化导出与顶层 Wrapper 端口名，不对专用 PS 引脚强加 PL 约束补丁 |
| **打开工程报 IP Locked** | 核对原工程工具版本与 IP Change Log；确需升级则在隔离分支重生成输出产品并重走仿真与时序验证 |
