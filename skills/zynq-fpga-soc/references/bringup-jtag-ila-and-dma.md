# 新板上电调试（JTAG ／ ILA）、启动介质进阶与 PL ／ DMA 缓存一致性

## 1 新板 JTAG 分层排错与安全内存访问

1. **五层递进顺序**（新板首调、改 DDR／MIO／时钟或介质无输出时优先切 **JTAG 启动模式** 排除旧介质干扰）：
   `1. JTAG 链识别目标核 → 2. OCM 跑最小串口打印 → 3. 同源初始化后跑有地址覆盖的 DDR 读写测试 → 4. 下载 bit、开启 FCLK 并释放复位后读写已知 PL 寄存器 → 5. 验证 FSBL 与介质冷启动`（JTAG 下载能跑 ≠ 介质冷启动通过）。
2. **同源初始化与禁扫未知地址**：
   - XSCT／XSDB 调用的 `ps7_init.tcl`／`ps7_init.c` 必须与本轮 `.hdf`/`.xsa` 及 FSBL 同源并记录哈希；目标选择、复位、初始化、PL 下载及程序运行顺序按当前工具版本与硬件状态生成（PS–PL 电平转换、FCLK 与复位释放须满足加载顺序，按该版脚本及官方流程执行 `ps7_post_config`；**访问 PL 前确认 `bit` 已配置、时钟与复位正常**）。
   - JTAG 内存读写仅限手册确认的安全地址与位宽，避开运行代码区、栈、保留区与活动 DMA 缓冲区，**读写前核查读清／写清副作用**；总线无响应时**保留最后一次访问记录与状态后再安全复位，严禁遍历探测未知物理地址**。
   - 同源初始化下 JTAG DDR 测试通过但介质冷启动失败时，按[串口最后成功阶段](media-write-and-boot-debug.md)定位。启动模式 Strap、`BOOT.BIN` 头和 FSBL 介质驱动只是候选原因。

## 2 ILA ／ VIO 在线逻辑分析仪证据门禁

1. **最小必要探针与自动采集**：优先读现有 AXI 状态／错误计数寄存器，不足时再围绕握手、FIFO、帧边界、DMA 错误与复位加最小探针；通过 `hw_server` + Tcl 脚本自动配触发、等待与导出 CSV／波形（参考 [UG908](https://docs.amd.com/r/2021.1-English/ug908-vivado-programming-debugging)）。
2. **严格剔除无效抓波证据**：抓波前核对 `.bit` 与 `.ltx` 严格配对、自由运行采样时钟存活及位宽映射；**未触发、采样时钟停振、窗口截断或 `.ltx` 错配一律属无效证据，严禁据此判信号正常**（先用已知必发事件验通采集链）。
3. **VIO 安全边界与发布版隔离**：**VIO 输出受板级安全范围约束，不得随意翻转外设使能、复位或外部驱动输出**；增删 ILA／VIO 会改变布局布线与时序，修复后**必须重编匹配的发布版 `.bit` 复验**，调试版证据不替代发布版。

## 3 SD ／ QSPI（含 >16 MB 大容量）、eMMC 与 FPGA Manager 热加载

1. **原理图核实、BootROM 规则与 >16 MB QSPI 陷阱**：
   - 从原理图核实启动设备、MIO Strap、JTAG 链模式、PLL bypass 与 MIO Bank 电压（不信丝印）；按 `UG585` 核查 BootROM 搜索规则（**SD 文件查找与 QSPI／NOR／NAND 偏移搜索范围／步进不可混套**）；设计 **golden image ／ 多启动（multiboot）** 时核对 ROM 搜索范围、镜像头与回退路径，**必须在目标介质上分别实测正常镜像启动与故障回退恢复**。
   - Zynq-7000 QSPI 容量 **>16 MB** 时，按 `UG585` 及 AMD AR# `57900`／`60803`／`57744` 全面核查单片／堆叠／双片并行连接拓扑、BootROM 寻址范围、**RSA ／ XIP 限制条件**、镜像头／复制头偏移及软复位后 Flash 寻址模式处理，**严禁无条件套用固定 `32 KB` ／ `16 MB` 分区布局**；烧写时选用匹配实际拓扑的 Flash 类型与 FSBL 并完整读回校验实际写入范围（Flash 编程成功 ≠ BootROM 冷启动／热复位可读；U-Boot 与内核分区偏移须与真实 Flash 容量及打包表一致，不把 PetaLinux 大容量示例偏移套给小 Flash）。
2. **Zynq-7000 eMMC 启动边界**：**eMMC 不是 Zynq-7000 BootROM 原生主启动介质**，须走 `QSPI（存 FSBL/U-Boot） → 引导加载 eMMC 内核与 rootfs` 等 UG821 受支持二级路线，并核对后级加载器的介质驱动与载荷位置。
3. **Linux FPGA Manager 运行时重加载安全顺序**：重加载 PL 前**必须先停上层应用、停止活动 DMA 与中断，按当前内核支持卸载 DT overlay ／ 解绑驱动并隔离活动总线**；加载完成、FCLK 开启且复位正确释放后再重新 probe 并回读硬件标识与真实数据通路，同时**明确记录加载失败时的恢复／回退方式**（状态显示 `operating` ≠ 数据通路正常）。

## 4 Linux FCLK ／ PL 中断映射与 DMA 缓存一致性

1. **FCLK 防被内核当作未用时钟关闭**：启动后 FCLK 停振先查 `/sys/kernel/debug/clk` 的 `enable_count` 与驱动设备树 `clocks` 引用；`clk_ignore_unused` **仅允许作为临时定位手段**，正式方案须在设备树与驱动中正确建立时钟依赖（FCLK 索引按当前内核 binding 核对，区分 Vivado 请求值、PLL 派生值与板端实际工作频率）。
2. **PL 中断号四级完整映射**：写清 `Vivado IRQ_F2P 位偏移（含 xlconcat 顺序） → 硬件 GIC ID → 设备树 interrupts SPI 编号（GIC ID 减 32） → Linux 驱动触发极性`，严禁混淆 GIC ID 与 DTS SPI 号。
3. **DMA 地址可见性与 Cache 一致性红线**：
   - 核对 PL 主设备经 **HP ／ ACP** 端口访问 DDR／OCM 的地址窗口与位宽（CPU 可访问 ≠ DMA 可达；**HP 端口不提供硬件 CPU Cache 一致性，ACP 一致性亦严格依赖正确的 AXI 事务属性与系统配置**）。
   - **裸机 ／ RTOS**：明确缓冲所有权、对齐、长度与完成判据，**按当前目标处理器与 BSP 规范执行缓存维护**（发送前 `clean`/`flush`、接收按缓存行对齐做 `invalidate` 并加内存屏障，防止未对齐冲掉相邻变量；**DMA 在途期间 CPU 严禁修改该缓冲**；配置非缓存区须核实 MMU 页表属性与隔离，严禁靠关全局 Cache 当正式修复）。
   - **Linux 驱动与用户态**：内核驱动规范使用 coherent 分配或 streaming DMA 映射（**streaming 映射必须检查 `dma_mapping_error`，按传输方向执行 sync 并在生命周期结束时配套释放**；区分物理地址、虚拟地址与 `dma_addr_t`）；用户态走驱动合法接口（CMA、`reserved-memory`、`u-dma-buf`），**严禁用 `/dev/mem` 盲猜地址、侵占内核内存或跳过缓存管理**（仅低速寄存器／中断用 UIO 时注意 UIO 不自动管理 DMA 内存）。

## 5 裸机 ／ FreeRTOS ／ 双核 AMP 与 PetaLinux ／ Buildroot 配置归属

1. **裸机 ／ FreeRTOS ／ 双核 AMP**：按版本区分 XSDK／HDF、Classic Vitis／XSA 与 Unified SDT 流程；核对链接脚本内存段与栈／堆预算；FreeRTOS 明确 tick 来源、堆方案与栈溢出检查，并**在板上实测任务调度与中断响应**；**双核 AMP** 先确认确属双核器件型号，按 `UG585`/`UG821` 核实 CPU1 启动入口与唤醒协议，物理隔离两核内存并明确共享内存属性、核间同步与缓存策略，严禁照搬固定地址。
2. **PetaLinux ／ Buildroot 配置入库与路线隔离**：PetaLinux 板级修改只放受版本管理的用户层（如 `system-user.dtsi`，不改 `pl.dtsi`/`pcw.dtsi`，**自定义板核对 PHY／内存／Flash 分区，严禁直接套用官方评估板 `MACHINE_NAME`**）；Buildroot 完整保存 `defconfig`、**`BR2_EXTERNAL`** 及外部 FSBL／DTS 来源。切换软件路线时必须重核全套依赖并独立验收，Linux 通过结论不替代裸机／RTOS。
