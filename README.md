# agent-harness

跨 **Codex CLI**、**Claude Code** 与 **Antigravity（AGY）** 共享的个人 AI 工程开发规范与按需加载技能底座。

通过**「常驻薄安全基线 + 项目根 `AGENTS.md` + 5 套自包含渐进披露 Skill（内置模板与参考页）」**分层解耦，将日常编码的常驻规范体积控制在 **~5.9 KB** 以内（远低于 AGY 24 KB 与 Codex 32 KiB 规则截断线），确保核心安全红线始终在场，同时在涉及工程建仓、ROS 2 机器人、Zynq FPGA／SoC、ARM Qt 工业平板或板卡自动验收时精准按需加载深度工程门禁。

## 1 架构分层与目录导航

| 层级 | 路径入口 | 何时加载 | 职责范围 |
| --- | --- | --- | --- |
| **全局常驻基线** | [baseline/AGENTS.md](baseline/AGENTS.md) | 每次会话常驻（~5.9 KB） | 破坏性清理与停进程禁令、数据目录与外设释放、禁改系统环境、凭据保护、硬件与行为约束授权、非核心故障隔离、根因追查、禁伪造通过、交付必填项 |
| **工程目录与文档 Skill** | [skills/project-scaffold-and-docs/SKILL.md](skills/project-scaffold-and-docs/SKILL.md) | 建仓、调目录／日志／依赖、维护文档或改通用界面时 | `src/tools/build/log/config/data/state/runs/third_party` 边界、文档同步矩阵、源码注释、长期测试保留、上位机截图视觉自检与遥操作展示隔离 |
| **ROS 2 与机器人控制 Skill** | [skills/ros2-robotics/SKILL.md](skills/ros2-robotics/SKILL.md) | ROS 2 节点／接口／launch／URDF、执行器控制与运动规划、机器人控制台、清理机器人工程过度防御时 | 节点与回调线程分工、`docs/ros_interfaces.md` 核对同步、实机分步禁设备 mock、五档调速（默认 `2/5`）、承重防坠落、异常五级处置、URDF 装配验证、离线运动基准、工业可用与反过度设计（一条命令启动、闭锁可解除、单源门限、禁运行期文件校验） |
| **Zynq FPGA ／ SoC Skill** | [skills/zynq-fpga-soc/SKILL.md](skills/zynq-fpga-soc/SKILL.md) | Zynq-7000／MPSoC／RFSoC 开发、仿真、打包与上板调试时 | 介质身份核验与完整读回、eFuse／关键参数禁猜、七步闭环、2018–2023 版本断点、RTL 仿真与时序、FSBL／DTB、JTAG／ILA／DMA 缓存一致性、坏输入检查器 |
| **ARM Qt 工业平板 Skill** | [skills/arm-qt-industrial/SKILL.md](skills/arm-qt-industrial/SKILL.md) | ARM Linux 触控平板 C++／Qt、RS-485／Modbus 与部署时 | 锁板端基础环境、先通单只读点、Qt GUI 与通信线程隔离、RS-485／Modbus RTU & TCP 点表换算、三层读数状态、禁重放旧写操作、ADB 测试接口与真板验收 |
| **板卡全自动验收 Skill** | [skills/board-auto-acceptance/SKILL.md](skills/board-auto-acceptance/SKILL.md) | 对裸机／RTOS／Linux 板卡或硬件按需求逐条取证验收时 | 需求转单句判据、最少充分证据、过滤过度测试（做／跳过／停止）、记录原值与复原读回闭环、五列逐条验收报告 |
| **内置工程与验收模板** | 随对应 Skill 自包含分发 | 新建项目、构建区、第三方依赖或交付硬件验收表时 | [project-AGENTS.md](skills/project-scaffold-and-docs/templates/project-AGENTS.md) · [project-README.md](skills/project-scaffold-and-docs/templates/project-README.md) · [build-README.txt](skills/project-scaffold-and-docs/templates/build-README.txt) · [third_party-README.txt](skills/project-scaffold-and-docs/templates/third_party-README.txt) · [acceptance-report.md](skills/board-auto-acceptance/templates/acceptance-report.md) |

## 2 一键安装与本机挂载

克隆仓库后执行单条命令，即可同时接入三端（若目标路径已有非本仓库的旧文件／目录，会自动移存至扫描目录外的 `~/.cache/agent-harness-backups/`，不静默删除，也不会在 `skills/` 内产生重复扫描副本）：

```bash
git clone git@github.com:g2uzi2018-stack/agent-harness.git ~/workspace/agent-harness
cd ~/workspace/agent-harness
python3 scripts/install.py
```

### 各端默认挂载位置

- **Codex CLI**：`~/.codex/AGENTS.md`（基线软链） + `~/.codex/skills/<skill-name>`（技能目录软链；兼容 `$CODEX_HOME`，若同时使用 `~/.agents/skills` 请勿重复放置同名副本；注意若存在非空 `~/.codex/AGENTS.override.md` 会按 Codex 优先级遮蔽 `AGENTS.md`，`--check` 会显式告警）
- **Claude Code**：`~/.claude/CLAUDE.md`（基线软链） + `~/.claude/skills/<skill-name>`（技能目录软链，兼容 `$CLAUDE_CONFIG_DIR`）
- **Antigravity（AGY）**：`~/.gemini/config/AGENTS.md`（基线软链） + `~/.gemini/config/skills.json`（路径指向本仓 `skills/`；注：`AGY_CONFIG_DIR` 环境变量仅供脚本测试隔离，AGY 客户端实际固定扫描 `~/.gemini/config/`）

### 常用维护与校验命令

```bash
# 只读校验：检查 YAML 头、Markdown 相对链接与标题锚点、字节预算及三端落盘一致性
python3 scripts/install.py --check

# 在不保留本源码仓库的离线目标板/容器上采用完整目录快照拷贝模式安装（各 Skill 均已自包含所需模板）
python3 scripts/install.py --mode copy
```

## 3 日常人工阅读与修改方式

1. **纯标准 Markdown**：所有基线、`SKILL.md`、`references/*.md` 与模板均为标准 UTF-8 文本，可在 GitHub 网页或任意编辑器（VS Code、Obsidian、Typora 等）中直接阅读与点击跳转。
2. **修改生效边界**：
   - **修改已有文件内容**（如编辑 `baseline/AGENTS.md` 或现有 Skill 下的 `.md`）：默认 `symlink` 模式下保存后**无需重跑脚本**，三端下一次新会话自动读取最新文本（若之前用 `--mode copy` 安装，则需重跑一次 `--mode copy` 同步）。
   - **新增、重命名或删除整个 Skill 目录**：需重新运行一次 `python3 scripts/install.py` 以同步 Codex 与 Claude 的逐目录软链（AGY 通过 `skills.json` 父目录扫描会自动识别新增目录；删除或改名旧 Skill 后同步清理对应软链）。
   - 每次修改后建议运行 `python3 scripts/install.py --check` 确认链接、锚点与体积预算通过后再提交 Git。
