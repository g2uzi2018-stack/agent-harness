# agent-harness

跨 **Codex CLI**、**Claude Code** 与 **Antigravity（AGY）** 共享的个人 AI 工程开发规范与按需加载技能底座。

本仓库分发一份全局基线和 5 套自包含 Skill。为避免常驻规则被截断，仓库以 AGY 24 KB 和 Codex 32 KiB 的规则截断线为设计参考，将全局基线控制在 6,500 字节以内。具体项目的约束与特例放在该项目的 `AGENTS.md`，专项参考页和模板按任务加载。

## 1 架构分层与目录导航

| 层级 | 路径入口 | 何时加载 | 职责范围 |
| --- | --- | --- | --- |
| **全局常驻基线** | [baseline/AGENTS.md](baseline/AGENTS.md) | 全局加载（约 5.9 KiB） | 破坏性清理与停进程禁令、数据目录与外设释放、禁改系统环境、凭据保护、硬件与行为约束授权、非核心故障隔离、根因追查、禁伪造通过、交付必填项 |
| **工程目录与文档 Skill** | [skills/project-scaffold-and-docs/SKILL.md](skills/project-scaffold-and-docs/SKILL.md) | 建仓、调目录／日志／依赖、维护文档或改通用界面时 | `src/tools/build/log/config/data/state/runs/third_party` 边界、文档同步矩阵、源码注释、长期测试保留、上位机截图视觉自检与遥操作展示隔离 |
| **ROS 2 与机器人控制 Skill** | [skills/ros2-robotics/SKILL.md](skills/ros2-robotics/SKILL.md) | ROS 2 节点／接口／launch／URDF、执行器控制与运动规划、机器人控制台、清理机器人工程过度防御时 | 节点与回调线程分工、`docs/ros_interfaces.md` 核对同步、实机分步禁设备 mock、五档调速（默认 `2/5`）、承重防坠落、异常五级处置、URDF 装配验证、离线运动基准、工业可用与反过度设计（一条命令启动、闭锁可解除、单源门限、禁以文件变化设定运行资格） |
| **Zynq FPGA ／ SoC Skill** | [skills/zynq-fpga-soc/SKILL.md](skills/zynq-fpga-soc/SKILL.md) | Zynq-7000／MPSoC／RFSoC 开发、仿真、打包与上板调试时 | 介质身份核验与完整读回、eFuse／关键参数禁猜、七步闭环、2018–2023 版本断点、RTL 仿真与时序、FSBL／DTB、JTAG／ILA／DMA 缓存一致性、坏输入检查器 |
| **ARM Qt 工业平板 Skill** | [skills/arm-qt-industrial/SKILL.md](skills/arm-qt-industrial/SKILL.md) | ARM Linux 触控平板 C++／Qt、RS-485／Modbus 与部署时 | 锁板端基础环境、先通单只读点、Qt GUI 与通信线程隔离、RS-485／Modbus RTU & TCP 点表换算、三层读数状态、禁重放旧写操作、ADB 测试接口与真板验收 |
| **板卡全自动验收 Skill** | [skills/board-auto-acceptance/SKILL.md](skills/board-auto-acceptance/SKILL.md) | 对裸机／RTOS／Linux 板卡或硬件按需求逐条取证验收时 | 需求转单句判据、最少充分证据、过滤过度测试（做／跳过／停止）、记录原值与复原读回闭环、五列逐条验收报告 |
| **内置工程与验收模板** | 随对应 Skill 自包含分发 | 新建项目、构建区、第三方依赖或交付硬件验收表时 | [project-AGENTS.md](skills/project-scaffold-and-docs/templates/project-AGENTS.md) · [project-README.md](skills/project-scaffold-and-docs/templates/project-README.md) · [build-README.txt](skills/project-scaffold-and-docs/templates/build-README.txt) · [third_party-README.txt](skills/project-scaffold-and-docs/templates/third_party-README.txt) · [acceptance-report.md](skills/board-auto-acceptance/templates/acceptance-report.md) |

## 2 一键安装与本机挂载

脚本需要 **Python 3.10 或更高版本**。当前 5 套技能用标准库即可校验。环境中已有 PyYAML 时脚本会使用它，否则只解析简单的单行 YAML 键值。

默认安装会写入三个客户端的用户配置目录，需要文件系统支持软链。以下命令使用 GitHub SSH 地址，已有仓库可直接在仓库根目录运行安装脚本。

```bash
git clone git@github.com:g2uzi2018-stack/agent-harness.git ~/workspace/agent-harness
cd ~/workspace/agent-harness
python3 scripts/install.py
```

### 各端默认挂载位置

- **Codex CLI**：`~/.codex/AGENTS.md`（基线软链） + `~/.codex/skills/<skill-name>`（技能目录软链；兼容 `$CODEX_HOME`，若同时使用 `~/.agents/skills` 请勿重复放置同名副本；若所选目录存在非空 `AGENTS.override.md`，脚本会报告基线被遮蔽，安装后的校验和 `--check` 都会返回 1）
- **Claude Code**：`~/.claude/CLAUDE.md`（基线软链） + `~/.claude/skills/<skill-name>`（技能目录软链，兼容 `$CLAUDE_CONFIG_DIR`）
- **Antigravity（AGY）**：`~/.gemini/config/AGENTS.md`（基线软链） + `~/.gemini/config/skills.json`（路径指向本仓 `skills/`；注：`AGY_CONFIG_DIR` 环境变量仅供脚本测试隔离，AGY 客户端实际固定扫描 `~/.gemini/config/`）

切换到 `copy` 模式时，三端的基线和各自 `skills/<skill-name>/` 都使用本地副本。AGY 的副本位于 `~/.gemini/config/skills/`，全部复制后才从 `skills.json` 注销本仓库路径。切回默认模式时先注册，再清理同名快照。两个模式都会在写入前核对目标路径和已有的 AGY 清单。路径冲突、清单损坏或待注册技能被过滤时，按报错修正目录或清单后重跑。若 `~/.gemini/config/skills` 是悬空软链或普通文件，先修复软链或移走占用该路径的入口再重跑。

替换内容不同的旧基线或同名技能时，脚本将原件移至 `$XDG_CACHE_HOME/agent-harness-backups/`（默认 `~/.cache/agent-harness-backups/`），输出对应路径。相同副本和指向本仓库对应条目的链接在切换模式时直接替换。AGY 清单按条目更新。如果 `skills.json` 是软链且需要改写，脚本会备份原链接，将更新后的清单写成普通文件，保留链接指向的外部文件。

安装逐项生效，后续写入失败时已完成的条目会保留。需要恢复旧内容时，可按安装输出将备份移回对应位置。

### 常用维护与校验命令

```bash
# 只校验仓库，未安装客户端也可运行
python3 scripts/validate_repo.py

# 同时只读核对三端落盘内容。可加 --mode symlink 或 --mode copy 指定预期模式
python3 -B scripts/install.py --check

# 离线快照安装，核对通过后客户端可脱离源码仓库使用
python3 scripts/install.py --mode copy
python3 -B scripts/install.py --check --mode copy
```

[仓库校验](scripts/validate_repo.py)检查 YAML 头、Markdown 相对链接与标题锚点、技能内链接范围和字节预算。基线、单个 `SKILL.md`、单篇 `references/*.md` 的上限分别为 6,500、10,000、20,000 字节。[安装脚本](scripts/install.py)的 `--check` 还核对软链指向、副本内容和 AGY 注册情况，不指定模式时逐项接受有效软链或副本。校验失败返回 1，成功仅说明文件符合检查条件，未验证客户端已加载。

## 3 日常人工阅读与修改方式

- 基线、技能、参考页和模板均为 UTF-8 文本。只改已有文件时，`symlink` 模式直接引用仓库，`copy` 模式需重新运行 `python3 scripts/install.py --mode copy`。
- 新增或改名技能时，保持目录名与 `SKILL.md` 的 `name` 一致，并按原安装模式重新安装。删除或改名后，脚本只处理仓库中现有的技能名。旧名软链或副本需核对来源后手动清理，`--check` 不会列出这些旧入口。
