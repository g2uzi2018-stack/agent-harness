# FSBL、Linux 设备树 ／ 内核与应用部署配套

## 1 FSBL：分别核验生成、编译链接与 OCM 预算

1. **同源硬件交接**：使用本轮匹配 `.hdf`/`.xsa` 生成 BSP，核对实际参与编译的 `ps7_init.c`/`.h` 哈希与目标 UART／SD／QSPI 启动外设配置；**BSP 目录生成成功 ≠ FSBL 已重编或可启动**。
2. **裸机工具链与浮点 ABI**：核对裸机 `compiler`/`archiver`/`linker`/`specs`/`multilib`/`newlib`/`libgcc`/CRT 及启动汇编的软硬浮点 ABI 完全一致（Linux 用户态应用另用匹配目标 rootfs 的交叉工具链）；编译器／归档器为空查 CPU driver 与生成环境，**工具崩溃先采集堆栈与动态库证据再做局部修复**；**严禁为消除 `_init`/`_fini` 链接报错而直接删掉 CRT 启动文件**（参考 [UG821 FSBL](https://docs.amd.com/r/en-US/ug821-zynq-7000-swdev/First-Stage-Bootloader)）。
3. **ELF 与 OCM 内存真实占用**：从 FSBL `.elf`、`.map`、符号表与反汇编核查架构、入口向量、`LOAD` 段文件与内存大小、`.bss`、栈／堆、链接范围、初始化／交接路径、**未解析符号与意外动态库依赖**，按启动布局精确核算 **Zynq-7000 OCM 装载预算**（**严禁用磁盘文件大小代替运行期内存占用**）。

## 2 Linux：从真实硬件交接反查最终反编译 DTB

1. **核对最终 `.dtb` 反编译结果（不只看源码 `.dtsi`）**：用 `dtc -I dtb -O dts` 反编译最终打入镜像的 DTB，逐项对照硬件交接表的 `reg`/`ranges`、IRQ 编号与触发方式（按 GIC binding 换算，不把 Vivado `IRQ_F2P` 位号或 GIC ID 跟 DTS SPI 号搞混）、`clocks`、`resets`/GPIO、DMA 通道、`compatible` 与 `status = "okay"`。
2. **清理幽灵参考板节点与核对 IP 版本**：核对 PS 内存大小、UART／SD／网口 PHY 地址与 `phy-mode`/RGMII 延时，**删掉当前板卡不存在的参考板遗留外设节点**；注意**同名 IP 不同大版本寄存器可能不兼容**，须核对目标内核驱动实际支持的版本。
3. **配置入库隔离**：保存内核与 Buildroot／PetaLinux `defconfig`、用户层设备树（如 PetaLinux 只改受版本管理的 `system-user.dtsi`，**严禁手改会被工具重生成覆盖的 `pl.dtsi`／`pcw.dtsi`**）；参考 [Buildroot 官方手册](https://buildroot.org/downloads/manual/manual.html)。

## 3 构建防旧文件覆盖与应用运行契约

1. **严防旧 XSA／旧产物静默混入**：检查 Makefile 与打包脚本，确认显式传入的新 `.hdf`/`.xsa`/`.bit` 未被脚本内部缓存或旧目录复制覆盖，在实际消费点打印并记录输入文件 SHA-256；打包必须显式校验各阶段最新产物，不盲信既有 `build/` 残余文件。
2. **应用 ELF 与板端互斥运行契约**：
   - 在目标 rootfs 中核对应用 ELF 架构、动态链接器路径（`PT_INTERP`）、`.so` 依赖与 GLIBC 符号版本（交叉编译通过 ≠ 板端可运行）。
   - 核实运行账号、目录权限、监听端口、服务自启顺序及 **DMA／采集设备独占互斥**（防止诊断脚本与主服务同时抢占同一硬件通道）。
   - 升级部署脚本须兼容新旧挂载布局，**严禁用旧挂载步骤遮蔽持久根分区上新安装的应用**；网络／日志等外围初始化设有限等待上限；密码学密钥严禁套用公开设备 ID 的降级弱随机处理。

## 4 PL 外设未 Probe 或读寄存器挂死五步排查链

按以下顺序逐级确认，**在确认 PL 已配置且时钟已开启前，严禁盲读 PL 物理地址（会导致 AXI 总线挂死／整机死机）**：
`1. 查 dmesg 驱动日志与 deferred probe 列表 → 2. 查板端 /proc/device-tree 实际生效节点的 status 与 reg → 3. 核对 compatible、内核 CONFIG 开关与 .ko 加载 → 4. 查 clocks/resets/interrupts 提供者及 /sys/kernel/debug/clk 中对应 FCLK 实际 enable_count 与频率 → 5. 查 FPGA Manager / 启动链的 PL 位流实际配置完成状态`
