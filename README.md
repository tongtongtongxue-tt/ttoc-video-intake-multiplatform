# TTOC 成片入库 v1.7.0

本版保留单仓单源上传架构，新增四项稳定性与多平台能力：
1. **瞬时分片报错门控重试**：兼容解析 `lark-cli` 大文件分片上传前导日志中的错误 JSON，仅对刚建行后偶发的 `800030302 (not_found)` 执行“退避 + 先回查原记录 + 确认无附件再重传”的受控重试，绝不重复建行或重复挂载。
2. **多日区间与可选日期对齐**：`batch_intake` 新增 `--from` / `--to`（最多 31 天，共享一次预检、客户解析与统一 `review.token`，汇总报告支持 `usage_report.py`）；新增可选开关 `--align-folder-date`（默认关闭），在同一次建行请求中把文件夹日期写入「成片完成时间」（零异步开销）。
3. **跨 Agent 统一同步**：`install_or_update.py` 新增 `--all-installed`（配合 `--workspace`）及 `install.ps1 -SyncInstalled`，一键同步本机所有已装 Agent（Codex / Antigravity 全局与工作区 / Claude Code）；新增 `deepseek` / `harness` 显式目标目录标签（不猜路径）。
4. **内置运行时升级**：`prepare_runtime.ps1` 与 `setup.ps1` 内置官方校验的 `lark-cli v1.0.100`，并支持 `prepare_runtime.ps1 -UpgradeCli`。普通代码升级无需重新授权。

详细规则和依赖见 [审查与部署](skills/lark-ttoc-video-intake/references/review-and-portability.md)。发布包由 build_release.py 本地生成，不自动推送 GitHub；历史 Release 不会自动更新。

v1.6.7 合并授权检查保护：检查失败不自动扫码，有效用户仅增补缺失的必要权限。首次登录或确认授权失效后由 Agent 显式使用 --start --reauthorize。保留 v1.6.5 安装功能及素材排除规则；不保证永久免扫码，不绕过企业审批。有效授权无需重绑。历史 Release 安装包未随源码更新。

本次更新：排除任一目录层级名称含“素材”的文件夹；日期层仅匹配纯日期名称；手动指定素材目录也会拒绝。整体入库流程不变，不删除历史记录，不需要重新授权（已有授权仍有效时）。

本地成片 → 按个人目录模板找客户和日期 → 本地防重 → 飞书视频发布记录（一片一行）→ 回查与按客户汇总。核心上传架构不变，飞书机器人不在本版范围内。

## 首选：文件夹整合包 + Agent 聊天配置

1. 下载当前仓库源码（Code → Download ZIP）并解压，将 `skills/lark-ttoc-video-intake` 整个文件夹交给 Agent 安装或更新，不是仅复制 SKILL.md。历史 Release 压缩包不会随源码更新，本次规则更新请使用当前源码。
2. 新建会话，说：“配置本机的 TTOC 成片入库。”Agent 检查并按需准备运行环境，引导最小飞书授权；需要本人网页确认或企业管理员审批的步骤不能代替。
3. 在聊天中提供自己的成片根目录和一个完整视频路径示例，也可以稍后提供。预览并确认首次样本后，日常直接说“上传今天的视频”。

Windows x64 的环境准备入口随 Skill 文件夹提供，缺环境时仍需联网下载，并遵守公司脚本策略；文件夹包不是离线运行环境包。无需同事自行安装 Node.js。Python 仍是底层依赖，由 Agent 按需准备独立运行时。macOS/Linux 尚未提供自动环境准备。
同一个文件夹用于三个 Agent；是否被发现以当前产品技能目录与版本为准。没有安装三个 Agent 产品本身，也不保证不同模型具有相同速度或准确率。

## 可选：双击安装完整包

1. 下载完整安装包并解压，不能只把 SKILL.md 附到聊天中。
2. Windows x64 双击 **Setup.cmd**，确认信任安装包并输入 **Y** 回车，再选择 Codex、Antigravity、Claude Code 或全部。安装器准备独立 Python 运行时和官方飞书 CLI，不要求手工安装 Node.js、npm 或 Python。
3. 安装结束后新建所选智能体的会话，说：“配置本机的 TTOC 成片入库。”安装阶段不要求填写根目录、不启动飞书授权。已有配置和登录状态保留。
4. Agent 引导必要的飞书授权，并询问自己的成片根目录及一个完整视频路径示例；暂时没有目录可以稍后提供。配置完成先预览，再确认上传。日常直接说“上传今天的视频”。Secret 只在本机安全输入入口填写，不发在聊天中。

首次安装会出现设置窗口；只对这次安装临时放行脚本，不修改系统永久策略。检测到 MachinePolicy/UserPolicy 已配置时停止，请 IT 审核。日常上传改用 CMD/Python 入口，不再运行 .ps1 脚本，不要求同事手动打开 CMD。
v1.6.3 将整合包安装与聊天中的个人配置分离；保留先给链接再生成二维码的授权流程。仅安装 Skill 文件不等于完成飞书授权或路径配置，不能直接宣称已可上传。
授权确认、企业审批、目标表编辑权限不能自动跳过。没有管理员权限不等于能绕过企业管理策略。
本版自动环境安装只覆盖 Windows x64；其他系统可评估已有 Python/CLI 的脚本安装，未完成跨系统验收。

## 支持各自的存片习惯

示例根目录由使用者自己选择，不带制作者盘符或客户映射：

| 相对目录 | 模板 |
|---|---|
| 客户/日期/视频 | {customer}/{date} |
| 日期/客户/视频 | {date}/{customer} |
| 客户/国家/日期/视频 | {customer}/{country}/{date} |
| 客户/日期/成片/视频 | {customer}/{date}/成片 |

视频可以叫 1.mp4、2.mp4。代号须先在本机绑定唯一客户；不根据模糊名称猜客户。模板最多六层，一个客户层和一个日期层；不承诺识别任意混乱目录。特殊单次任务可给完整文件夹和客户，仍须在配置根目录内。

## 授权精简

不搜索云文档标题，直接使用配置的 Base 和数据表 ID。
采用七项精确 scope，而非整个 base/all 域；不会主动申请 search:docs:read。
[权限表、首次授权和排障](skills/lark-ttoc-video-intake/references/installation-and-auth.md)。

已授权账户不会被自动撤权；升级也不会重置 Secret。企业仍可能审批必要权限。

## 更新到同事电脑

把**完整新包**给同事，解压后再次双击 Setup.cmd 选择原平台；有效登录复用，个人配置不覆盖。
或让智能体执行“将这个完整发布包里的 TTOC Skill 更新到当前平台”。
同机多个平台分别更新；更新后新建会话。旧代码自动备份，私有路径/账本/映射/凭证保留。
不要共享个人运行目录。不会静默远程更新其他同事电脑。

## 已有运行环境的管理员入口

在仓库目录运行（受系统执行策略约束，不建议自行关闭公司策略）：

```powershell
.\install.ps1 -Platform all
.\install.ps1 -SyncInstalled -ProjectRoot "D:\项目目录"
.\install.ps1 -Platform codex -Scope project -ProjectRoot "D:\项目目录"
.\setup.ps1 -Platform codex -DryRun
```

install.ps1 仅安装/更新技能；setup.ps1 才准备完整环境。Setup.cmd 默认不带 -Authorize。管理员仍可显式使用 setup.ps1 -Authorize 打开交互授权向导；也可同时提供 -Root 和 -Layout 提前配置路径，省略两者就留待聊天配置。
便携 Python 是上传脚本的运行依赖，不等于移除 Python；原生 CLI 路线不依赖 Node.js。
联网下载使用固定版本与 SHA-256 校验；下载失败不会改用不可信镜像。

## 可靠性与用量

小模型只需执行一个固定脚本，目录判断、客户验证、防重和恢复由代码处理。无新增且本地已确认完成时不调用飞书。
只把客户级摘要交给模型，完整日志留本机。视频二进制不进入模型上下文，但传输流量、耗时和平台存储仍存在。
不承诺所有模型同速/同准确率；本地运行日志也不能等同模型 Token 或账单。
本地防重不解决多台电脑同时上传同一文件，团队需划分客户/日期负责人。

## 安全与发布

本包含企业目标 Base 结构，应放企业私有仓库。不得发布 Secret、Token、config.json、客户缓存、账本、日志或视频。
当前版本提供隔离测试；首次授权及新电脑实际上传仍需用一个经批准的样本验收，不把模拟测试写成生产验证。
管理员可运行 python build_release.py 生成白名单发布包；不会自动推送 GitHub。

- [Codex](platforms/codex.md)
- [Antigravity](platforms/antigravity.md)
- [Claude Code](platforms/claude-code.md)
- [日常使用和更新规范](skills/lark-ttoc-video-intake/references/daily-use-and-update.md)
