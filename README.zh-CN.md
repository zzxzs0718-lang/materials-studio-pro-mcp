# Materials Studio Pro MCP

**简体中文** ｜ [English](README.md)

[![tests](https://github.com/zzxzs0718-lang/materials-studio-pro-mcp/actions/workflows/tests.yml/badge.svg)](https://github.com/zzxzs0718-lang/materials-studio-pro-mcp/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![platform](https://img.shields.io/badge/platform-Windows-lightgrey)
![license](https://img.shields.io/badge/license-MIT-green)

一个本地 [MCP](https://modelcontextprotocol.io) 服务器，在 Windows 上通过 `MaterialsScript`（Perl）和 `RunMatScript.bat` 无界面地驱动 **BIOVIA Materials Studio**。已在 Materials Studio **20.1** 与 **24.1**（客户端版和 x64 Server 版）上实测。

它最早由两个开源项目合并而来。0.4 版把工具层整体重写；下表记录的是「设计思路从哪来、哪些值得保留」：

| 来源 | 对本项目设计的影响 |
| --- | --- |
| [noc228076/Materials-Studio-mcp](https://github.com/noc228076/Materials-Studio-mcp) | 自动发现 Materials Studio、类型化的工具接口、结构建模工具集，以及带标记 JSON 解析的作业运行器 |
| [DrYe1109/MS-MCP](https://github.com/DrYe1109/MS-MCP) | CIF 抓取策略（域名白名单 + 字节上限）、workspace 读取工具，以及 `MS_MCP_*` 环境变量约定 |

刻意**不包含**：GUI 队列（`ms_gui_*`，需要在 Materials Studio GUI 进程里常驻一个 `.pl` 循环）、远程 CASTEP 批量 SSH 驱动、Web 面板。它们都依赖 GUI 进程，无法通过 stdio 无界面工作，而这正是本服务器的定位。

**24 个工具** ｜ **不依赖外部服务** ｜ **Windows + Materials Studio 20.1/24.1** ｜ **MIT**

> 通过 `RunMatScript.bat` 真正驱动本机安装的 Materials Studio。
> 所有建模与模拟工具都接受 `dry_run: true`，只返回它将要执行的 Perl，不启动软件。

```mermaid
flowchart LR
    client["MCP 客户端<br/>(stdio)"] -->|工具调用| tools
    subgraph server["materials-studio-pro-mcp"]
        tools["tools/<br/>24 个工具"] --> perlgen["perlgen<br/>生成 MaterialsScript"]
        tools --> catalog["catalog<br/>分子模板 · 结构库"]
        perlgen --> job["job<br/>独立作业目录 + 启动"]
        job --> envelope["envelope<br/>标记式 JSON"]
        tools --> extra["cif · workspace"]
    end
    job -->|RunMatScript.bat| ms["Materials Studio<br/>20.1 / 24.1"]
    ms -->|stdout + MatStudioLog.htm| job
    envelope -->|解析后的结果| client
```

<details><summary><b>目录</b></summary>

- [工具（24 个）](#tools)
- [模块结构](#layout)
- [环境要求](#requirements)
- [安装](#install)
- [客户端配置](#client)
- [配置项](#config)
- [测试](#tests)
- [Materials Studio 的实际行为](#behaviour)
- [模块授权](#licensing)
- [安全](#safety)
- [限制](#limits)
- [来源与许可](#provenance)

</details>

<a name="tools"></a>
## 工具（24 个）

**状态与原始执行**
- `material_studio_get_status` — 启动器路径、安装目录、结构库、workspace、CIF 策略
- `material_studio_list_script_templates` / `material_studio_validate_script`
- `material_studio_run_script` — 在独立作业目录中执行任意 MaterialsScript Perl

**结构建模**
- `material_studio_build_molecule`、`material_studio_build_tnt`
- `material_studio_build_crystal`、`material_studio_build_supercell`、`material_studio_build_surface_slab`
- `material_studio_search_builtin`、`material_studio_load_builtin`
- `material_studio_import_export`、`material_studio_structure_summary`
- `material_studio_list_atoms` — 逐原子元素与笛卡尔坐标，周期体系另给分数坐标
- `material_studio_molecule_templates`

**CIF 抓取**
- `material_studio_fetch_cif` — 从 COD 下载条目（`1010364` 或完整 URL）到 workspace，受限域名、限制字节，并返回晶胞与化学式摘要

**模拟计算**
- `material_studio_forcite_optimize`、`material_studio_forcite_dynamics`
- `material_studio_dmol3_optimize`、`material_studio_castep_calculate`、`material_studio_castep_energy_script`
- `material_studio_reflex_xrd`

**工作区文件**
- `material_studio_workspace_list`、`material_studio_workspace_read` — 浏览/读取服务器产出的文件，严格限制在 workspace 根目录内

所有建模与模拟工具都支持 `dry_run: true`：只返回生成的 Perl，不启动 Materials Studio。

工具名控制在 37 个字符以内，因为完整名 `mcp__<serverName>__<tool>` 必须塞进部分客户端的 64 字符上限——超长的名字会被截断，变得无法调用。

相对路径的 `input_file` / `output_file` / `source_file` 会解析到 `MATERIAL_STUDIO_WORKSPACE`，所以 `output_file: "water.xsd"` 会落在你的 workspace 里，而不是作业的临时目录。每个作业的 Perl 脚本、日志与捕获的 JSON 都保存在 `<workspace>/.material-studio-mcp/jobs/<job-id>/`，而 `workspace_*` 工具会隐藏这个目录。

当 Materials Studio 自己报告运行失败（`Completion status: (FAIL)`）时，工具返回 `ok: false` 并在 `error` 中给出 MaterialsScript 的原始原因，同时保留完整作业记录用于排查。

<a name="layout"></a>
## 模块结构

| 模块 | 职责 |
| --- | --- |
| `discovery.py` | 启动器 / 安装目录 / 结构库发现，环境变量解析 |
| `job.py` | 独立作业目录、子进程启动、结果折叠 |
| `envelope.py` | 标记式 JSON 结果协议、混合编码解码、日志指标提取 |
| `perlgen.py` | 每个操作一个 MaterialsScript 生成器 |
| `schema.py` | 类型化输入；把相对路径解析到 workspace |
| `catalog.py` | 由几何参数生成的分子模板、结构库搜索 |
| `tools/` | 按领域拆分（`status`、`structure`、`build`、`simulate`、`library`） |
| `cif.py` | COD 抓取，域名白名单 + 流式字节上限 |
| `workspace.py` | 沙箱化的产物列举与读取 |

0.4 版是工具层的整体重写：工具名与参数保持不变，Perl 程序、作业运行器和结果信封格式都是新的。

<a name="requirements"></a>
## 环境要求

| | |
| --- | --- |
| 操作系统 | Windows（MaterialsScript 与 `RunMatScript.bat` 仅限 Windows） |
| Materials Studio | 20.1 或 24.1，客户端版或 x64 Server 版；你调用的模块必须已授权 |
| Python | 3.10+（仅服务器本身需要） |
| 客户端 | 任意 stdio MCP 客户端 |

服务器在导入时不会启动 Materials Studio；它在首次使用时就地发现 `RunMatScript.bat` / `RunMatserver.bat`，并通过 `material_studio_get_status` 汇报发现结果。

<a name="install"></a>
## 安装

```powershell
git clone https://github.com/zzxzs0718-lang/materials-studio-pro-mcp.git
cd materials-studio-pro-mcp
uv sync
uv pip install pytest        # 仅开发时需要
```

入口：`.venv\Scripts\python.exe run_server.py`（无需安装步骤），或 `uv pip install -e .` 之后使用 `materials-studio-pro-mcp` 命令。

<a name="client"></a>
## 客户端配置（stdio）

任意 stdio MCP 客户端。把 `<repo>` 换成克隆目录，`<workspace>` 换成服务器可写的文件夹：

```json
{
  "mcpServers": {
    "materials-studio-pro": {
      "command": "<repo>\\.venv\\Scripts\\python.exe",
      "args": ["run_server.py"],
      "cwd": "<repo>",
      "env": {
        "MATERIAL_STUDIO_WORKSPACE": "<workspace>",
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

CASTEP / MD 这类长任务可能超过客户端默认的工具超时；如果你的客户端支持，把超时调大（例如 `toolCallTimeoutMs: 3600000`）。

<a name="config"></a>
## 配置项

| 变量 | 默认值 | 作用 |
| --- | --- | --- |
| `MATERIAL_STUDIO_RUNNER` | 自动发现 | 显式指定 `RunMatScript.bat` / `RunMatserver.bat` |
| `MATERIAL_STUDIO_HOME` | — | 安装目录，例如 `C:\Program Files (x86)\BIOVIA\Materials Studio 24.1` |
| `MATERIAL_STUDIO_WORKSPACE` | 进程当前目录 | 作业输出根目录，也是 workspace 工具的边界 |
| `MATERIAL_STUDIO_CORES` | `1` | 传给启动器的 `-np` 值 |
| `MATERIAL_STUDIO_STRUCTURES` | 自动探测 `share\Structures` | 内置结构库 |
| `MATERIAL_STUDIO_SCRIPT_TIMEOUT` | `3600` | 单个脚本超时（秒） |
| `MS_MCP_ALLOWED_CIF_HOSTS` | `www.crystallography.net,crystallography.net` | CIF 下载白名单 |
| `MS_MCP_MAX_CIF_BYTES` | `10MiB` | CIF 大小上限（限定 1 KiB – 100 MiB） |

<a name="tests"></a>
## 测试

```powershell
.venv\Scripts\python.exe -m pytest -q
```

单元测试从不启动 Materials Studio，因此在任何机器上都能跑。要验证真实安装：先调用 `material_studio_get_status`，再跑一个 `dry_run: true` 的工具和一个最简单的 `material_studio_run_script`，确认无误后再提交长任务。

<a name="behaviour"></a>
## Materials Studio 的实际行为

以下都是在真实安装上测出来的，不是从上游文档抄来的。除非特别说明，各条在 20.1 与 24.1 上都复现过。

- `Documents->New(...)` 永远返回**非周期**文档，没有 `Lattice3D`。因此 `build_crystal` 通过 `Tools->CrystalBuilder->Crystal` 建晶胞（`SetSpaceGroup` → `SetCellParameters` → `Build`）。空间群由构建器应用，分数坐标会按对称性展开（NaCl：`F m -3 m` 下 2 个坐标 → 8 个原子，`space_group: "FM-3M"`）。
- `material_studio_build_surface_slab` 返回 `ok: false` 且带 `unsupported: true`：`Tools->SurfaceBuilder->CleaveSurface` 返回的 `Task` 无法在无界面脚本里设置源文档（`Source document has not been set`）。请在 GUI 里解理，再把保存的 `.xsd` 交给其他工具。
- `material_studio_reflex_xrd` 只接受 `TwoThetaMin` / `TwoThetaMax`（在 `Reflex->ChangeSettings` 上）以及 `CreateReflectionsStudyTable`（在 `Run` 上）。`StepSize` 与 `XRaySource` 被两个入口都拒绝，所以这些参数被删掉，而不是默默忽略。一次运行返回衍射表（COD 1010364 测试晶胞为 96 行）。
- Forcite 没有 `Convergence` 设置。`material_studio_forcite_optimize` 从 `$results->Structure` 取优化后的几何，并汇报 `$results->Converged`；如果导出导入的文档，导出的是初始几何。
- Forcite Dynamics 无法在无界面脚本里设置系综、温度、步数或热浴：`Modules->Forcite->ChangeSettings`、`Forcite->Dynamics->ChangeSettings`（更早就会以 `State pointer is NULL` 失败）和 `Forcite->Dynamics->Run` 都拒绝这些键。因此 `material_studio_forcite_dynamics` 只暴露 `forcefield` / `quality`，其余使用任务默认值；这些参数被删掉，而不是接受后忽略。
- 内置结构库（`share/Structures`）在 24.1 上是 `.xsd`，在 20.1 上是 `.msi`。`search_builtin` 两者都匹配，`load_builtin` 原样复制；复制出来的 `.msi` 用其他工具导入是正常的。
- 当 MS 返回空的 `ChemicalFormula` 时，`structure_summary` 会退化为按原子计数生成化学式，并从 `Lattice3D->GroupName` 读空间群。

<a name="licensing"></a>
## 模块授权

Materials Studio 各模块单独授权，许可证包决定哪些能跑：

- 在最近一次验证所用的 20.1 上，DMol3、Forcite（优化与动力学）、CASTEP、Reflex 全部可运行：DMol3 返回 `converged: true` 和总能，Forcite 写出了收敛/能量表，CASTEP 的 Coarse `Energy` 返回 `success: true`。
- 在更早的 24.1 上，DMol3 与 Forcite **未授权**（`Failed to checkout MS_dmol license`、`Feature: MS_forcite_site … FlexNet error:-25,147`），CASTEP 也报授权错误。

服务器不主动探测许可证：它照常提交任务，并把 Materials Studio 的原始信息透出。当 MaterialsScript 报告 `success = false`（DMol3/CASTEP）时，工具返回 `ok: false` 并把该信息放进 `error`，所以缺少模块不会伪装成计算成功。

<a name="safety"></a>
## 安全

- `material_studio_run_script` 会在 Materials Studio 进程里执行任意 Perl。只把这个服务器接给你信任其本机 shell 权限的客户端。
- CIF 下载只允许 https + 白名单域名，重定向目标会重新校验，字节上限在流式传输中强制执行。
- workspace 工具会解析每个路径，拒绝任何逃出 workspace 根目录的访问（包括符号链接与 Windows junction）。

<a name="limits"></a>
## 限制

- 每个服务器进程同时只跑一个作业：`RunMatScript.bat` 是同步启动的，运行器没有队列。
- `material_studio_build_surface_slab` 无法无界面工作（`unsupported: true`）；请在 GUI 里解理，把保存的 `.xsd` 交给其他工具。
- 没有 GUI 队列、没有远程 CASTEP 批量驱动、没有 Web 面板——这些都需要一个运行中的 Materials Studio GUI 进程，无法通过 stdio 驱动。
- 电荷、光谱与电子结构来自你调用的那个 Materials Studio 模块；服务器只负责搬运结构并解析模块打印出来的内容。

<a name="provenance"></a>
## 来源与许可

工具接口的设计始于两个上游项目：

- `noc228076/Materials-Studio-mcp` — 类型化工具层、带标记 JSON 解析的作业运行器、MaterialsScript 自动发现等思路。它的代码**没有许可证文件**，所以本项目一行都没有使用。
- `DrYe1109/MS-MCP`（MIT）— CIF 抓取的白名单与字节上限、workspace 检查，以及 `MS_MCP_*` 环境变量约定。

自 0.4.0 起，每个模块都是为本项目编写的：`discovery`、`job`、`envelope`、`perlgen`、`schema`、`catalog` 与 `tools/` 替换了原先的派生代码；`cif.py` 与 `workspace.py` 从一开始就是原创。上面各节记录的是在真实安装上测出的行为，这部分值得保留下来。
