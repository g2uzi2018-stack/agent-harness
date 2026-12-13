# Zynq UltraScale+ MPSoC ／ RFSoC 专项与首个偏离点排错法

本页补充 **Zynq UltraScale+ MPSoC** 与 **RFSoC** 相对 Zynq-7000 的架构增量，以及跨家族通用的软硬件接口与首个偏离点故障定位规范。安全红线与七步闭环继承 [SKILL.md](../SKILL.md)。

## 1 Zynq UltraScale+ MPSoC 核心核对项

1. **明确目标处理器域（APU vs RPU）**：
   - 部署裸机、RTOS 或 Linux 软件前，先确认目标运行在应用核（**APU**，Cortex-A53）还是实时核（**RPU**，Cortex-R5F，锁步或分核模式）。
   - APU 与 RPU（或 PS 与 PL）共用外设、中断或 DDR／OCM 缓冲区时，必须在设计说明中明确：**由谁初始化配置、由谁接收并清除中断、由谁维护缓存一致性与内存隔离属性**。
2. **启动镜像多载荷链核对**：
   - 改动启动配置或 BIF 时，对照本项目启动镜像清单逐一核对 **PMUFW**（平台管理固件）、**CSU**、**FSBL**、**BL31（ATF）**、**PL 位流**、**RPU 固件**、**U-Boot ／ Linux** 等实际组件、各载荷的 `destination_cpu`／异常级别（EL）与加载先后顺序（勿混套 Zynq-7000 的 `zynq` Bootgen 架构参数）。
   - 官方依据：[AMD UG1085 Zynq UltraScale+ Device TRM](https://docs.amd.com/r/en-US/ug1085-zynq-ultrascale-trm) · [UG1137 Software Developer Guide](https://docs.amd.com/r/en-US/ug1137-zynq-ultrascale-mpsoc-swdev)。

## 2 Zynq UltraScale+ RFSoC 核心核对项

1. **继承 MPSoC PS 规范**：PS 处理器域、缓存、设备树与启动载荷链全部按上节 MPSoC 规则核对。
2. **RF Data Converter（RF-ADC ／ RF-DAC）必查门禁**：
   - 核对 RFSoC 具体代次（Gen1／Gen2／Gen3／DFE）、实际启用的转换器组（**`tile`**）与通道编号、外部／片内参考时钟拓扑、采样率、抽取／插值倍数与奈奎斯特区配置。
   - 上板后必须回读核实各启用 **`tile` 的启动状态机进度（Power-on sequence state）**；启用片内射频 PLL 时必须核实 **PLL 锁定状态（Lock status）**。
   - 使用已知测试输入（或环回／仪器可测输出）验证数字与模拟数据通路；存在多通道或跨 **`tile` 相位／延迟对齐（MTS，Multi-Tile Synchronization）** 要求时，须单独采集并验证跨 `tile` 同步证据。
   - 官方依据：[AMD PG269 Zynq UltraScale+ RFSoC RF Data Converter](https://docs.amd.com/r/en-US/pg269-rf-data-converter)。

## 3 跨家族软硬件寄存器契约与“首个偏离点”排错法

1. **软硬件接口契约维护**：
   - 在工程接口文档中集中维护自定义 PL 寄存器的偏移地址、位域定义、复位默认值、读写权限，以及**读清（Read-to-Clear）／写一清零（W1C）**等访问副作用。
   - 写明中断触发方式（电平／边沿）与软件清除顺序，以及 DMA 缓冲区所有权与 Cache `clean`／`invalidate` 责任方；接口变更时同次更新 RTL、驱动与文档。
2. **定位信号或数据“第一次偏离预期”的位置**：
   - 先核实板上当前实际运行的位流哈希、软件版本与加载配置，完整保留初始输入与异常症状。
   - 选择能够**二分排除候选原因**的观测点，优先利用既有状态寄存器、计数器与日志；**用 JTAG／devmem／驱动读寄存器前，必须先确认该寄存器无“读后清零／推进 FIFO”副作用**。
   - 确需临时加 ILA 探针时，单独记录调试版位流哈希；问题修复后，**必须切回不含临时补丁的正式交付版本**重跑原失败工况及相邻受影响功能。
   - 典型二分路径（如按键“按下却上报松开”）：保持按下与松开两态，同时比对原理图有效电平、GPIO 原始输入寄存器位与应用层布尔值——原始位符合电路而应用相反则修应用极性换算；原始位恒定不变则查三态方向、XDC 引脚约束与硬件焊接连线。
