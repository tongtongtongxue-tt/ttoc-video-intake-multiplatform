---
name: lark-ttoc-video-intake
description: 将本地路径盘、文件夹或用户提供的 MP4/MOV 成片逐条写入飞书「Koala Global 运营系统」的「视频发布记录」，按客户名、合同编号或本地客户代号定位关联客户，并使用本机私有客户映射、SHA-256 缓存、防重账本和每日运行日志完成当天批量入库及用量统计。用户提到成片入库、扫描客户标识/日期文件夹、上传今日新视频、一键批量上传、补传失败视频、检查哪些视频未上传、避免重复上传、统计上传用量、检查上传环境、安装或更新本技能，或为同事选择个人成片根目录、配置飞书 CLI、首次授权及排查反复绑定 App ID/App Secret 时使用。
---

# TTOC 本地成片入库

使用本 Skill 自带脚本和 `lark-cli` 操作飞书多维表格，并读取 [Koala Global 字段映射](references/koala-global-schema.md)。处理本地目录时同时读取 [本地成片目录规则](references/local-folder-rules.md)；配置、客户缓存、运行锁和日志位置读取 [v1.5 配置与日志](references/v1.1-config.md)。为新电脑或同事安装、更新、配置、授权、重新绑定或排查授权循环时，必须先读取 [飞书 CLI 安装与最小权限授权](references/installation-and-auth.md)。同事日常使用或管理员发布更新时读取 [日常使用与更新规范](references/daily-use-and-update.md)。

本 Skill 使用开放的 `SKILL.md` 目录结构，可安装到 Codex、Antigravity 或 Claude Code。平台只负责发现和执行 Skill，上传、防重、日志与飞书身份规则在三个平台保持一致。Codex 环境若已安装 `lark-shared`、`lark-base` 可同时遵循；其他平台不依赖这些辅助 Skill。

## 安装与首次授权硬规则

- TTOC 初次授权禁止使用通用的 `auth login --recommend` 或 `--domain all`；只发起 `auth login --domain base --no-wait --json`。
- 在飞书授权页保持“一并开通并授权消息与群组、通讯录、云空间、文档、多维表格、幻灯片、妙记、邮箱、应用的权限”未勾选。
- 若页面出现任务、任务清单、企业邮箱、妙记等与视频入库无关的“需审核权限”，取消该轮授权并重新生成仅含 Base 域的链接，不继续申请这些权限。
- App ID/App Secret 配置成功后不得因 user 授权失败、缺 scope 或 Base 资源权限不足而重新运行配置或重置 Secret；先按授权 reference 判断问题层级。
- 终端输入 Secret 时只显示一个 `*` 或不回显属于掩码行为，不能据此判断 Secret 只有一位或保存失败。

## 日常交互与持久授权硬规则

- 日常入口是当前智能体对话，不要求使用者打开 CMD、PowerShell 或手动复制命令。用户说“检查今天的新视频”“上传今天的视频”“上传 9.30 视频”等自然语言后，由 Agent 在后台执行本 Skill 脚本并返回摘要。
- 飞书应用凭证和 user 登录只在首次安装时配置一次。每次上传前运行 `auth status --json --verify` 只是静默检查当前身份，不等于重新授权。
- 身份验证仍然有效时，禁止运行 `auth login`、`config init --new`、要求扫码或要求重新输入 App ID/App Secret。
- 只有 CLI 明确返回 user 身份缺失、登录过期或授权被撤销时，才发起一次 Base 最小授权；授权成功并验证本人身份后，恢复原上传请求，不让用户重新描述批次。
- 缺少单个 scope 时只做最小增量授权；Base 资源 ACL、字段变化、客户不唯一和文件问题都不是重新登录的理由。
- 底层上传仍由本机 Python 和飞书 CLI 执行。普通使用者只看当前智能体中的进度摘要和最终结果；原始终端输出仅在排障或用户明确要求时展示。

本 Skill 当前只处理 Codex 可访问的本地盘、移动盘、NAS 或共享盘；飞书机器人聊天附件不属于本地流程。

每台电脑首次安装时必须由实际使用者选择自己的成片根目录，禁止从共享 Skill 继承制作者的盘符。日常目录结构是 `<成片根目录>\<客户标识>\<日期>\<视频>`；`<客户标识>` 可使用客户名、合同编号或已在本机绑定的客户代号。迁移到服务器、NAS 或新路径盘时，只替换受控根目录，后续客户匹配、指纹防重和飞书入库步骤保持不变。

## v1.5 维护能力

- `batch_intake.py` 使用本机进程锁；返回 `already_running` 时报告已有任务，不重启、不绕过锁。
- 当本地没有当天视频，或全部文件以路径、大小、修改时间、SHA-256 和 `uploaded` 账本状态精确命中时，直接返回成功且保持飞书调用数为 0。
- 用户说“检查上传环境”“运行自检”时执行 `scripts/self_check.py`；它只读检查路径、账本、CLI、本人身份、Base、数据表和字段，不创建记录或上传附件。
- 用户说“安装/更新 Skill”时使用发布包中的 `scripts/install_or_update.cmd` 或 `install_or_update.py`。只替换 Skill 代码，禁止复制或覆盖 `%LOCALAPPDATA%\Codex\lark-ttoc-video-intake`。
- 用户提供新版发布包目录并说“更新 TTOC Skill”时，由 Agent 直接运行更新器；不要让普通使用者进入 CMD。更新成功后提示新建当前平台会话以重新加载 Skill。

## 接受与解释请求

至少取得：

- 一个或多个视频文件、明确文件夹，或足以唯一定位目录的客户标识和日期。
- 客户名、合同编号或本机已绑定客户代号中的至少一项；优先使用合同编号。

支持 `.mp4`、`.mov`。文件夹只读取直接子级，按文件名自然排序；忽略隐藏、临时和非视频文件。纯数字文件名和描述性文件名都允许。

- 用户说“检查”“预览”时只扫描和查询，不创建记录。
- 用户明确说“上传”“入库”“补传”且目录与客户唯一时，视为已授权本次新增和附件上传，不重复询问确认。
- 用户说“上传今天/今日的视频”“继续上传新视频”“把今天剪过的片子上传”且未给路径时，按 `Asia/Shanghai` 的当天日期处理本机配置的成片根目录：只枚举直接客户标识子目录及其匹配当天的直接日期子目录，不递归扫描历史日期、素材或工程目录。
- 零个或多个目录、零个或多个客户、合同与客户名冲突时必须先让用户消歧。

## v1.5 当天批量入口

优先使用 `scripts/batch_intake.py` 完成当天整批流程；它在本地压缩飞书原始输出，只向 Codex 返回摘要。

首次运行且配置不存在时，先询问实际使用者要使用的本机绝对路径。不得建议或自动填入技能制作者的盘符；推荐使用空间充足且长期固定的数据盘，例如 `D:\TTOC成片`。目录准备好后创建配置；已存在时禁止覆盖：

```powershell
python <skill_dir>\scripts\batch_intake.py --init-config --root "<本机成片根目录>"
```

给新同事安装时，Windows 可双击 `scripts\setup_colleague.cmd`，或运行 `python <skill_dir>\scripts\setup_colleague.py` 使用交互式路径向导。

以上命令是 Agent 内部执行接口。安装完成后的同事日常只需在 Codex、Antigravity 或 Claude Code 中提出自然语言请求；`.cmd` 文件仅作为智能体无法启动脚本时的备用入口。

用户说“检查/预览今日新视频”时运行只读预览：

```powershell
python <skill_dir>\scripts\batch_intake.py --date today
```

用户明确说“上传/入库今日新视频”且无需消歧时运行：

```powershell
python <skill_dir>\scripts\batch_intake.py --date today --commit
```

程序必须先完成整批目录、身份、字段、客户和本地状态预检，再开始第一条写入。任一日期目录歧义、客户不唯一、字段变化、`planned`、不稳定、过大或不可读文件都阻止整批写入。`--offline` 只用于已有映射的本地预览，禁止与 `--commit` 同时使用。

明确单个目录、恢复异常账本或人工分步核对时，再使用下文的 `local_intake.py` 原子流程。

## 1. 扫描本地视频并检查防重状态

使用本 Skill 自带的 `scripts/local_intake.py`；从本文件所在目录解析脚本绝对路径，不要复制脚本到业务目录。

用户给出明确文件夹时：

```powershell
python <skill_dir>\scripts\local_intake.py scan `
  --folder "D:\TTOC成片\客户代号A\9.4" `
  --contract "HT2026-001" `
  --base-token "KVpvbBlL4aOepUsoyoscwyZZnMe" `
  --table-id "tblLZArVLQYN1sCN"
```

用户只给合同/客户/日期时，用重复 `--root` 在受控根目录的直接子级中定位：

```powershell
python <skill_dir>\scripts\local_intake.py scan `
  --root "<本机成片根目录>" `
  --contract "HT2026-001" --customer "<客户名或本机代号>" --date "9.4" `
  --base-token "KVpvbBlL4aOepUsoyoscwyZZnMe" `
  --table-id "tblLZArVLQYN1sCN"
```

用户要求上传当天全部新视频时，先对 `<成片根目录>\<客户标识>\<当天日期>` 做一次轻量目录发现，形成客户目录清单；再逐客户唯一匹配 Base 合同，并分别调用扫描器。不要递归扫描整个根目录，也不要读取非当天目录。已知同一批次的 Base 身份和字段预检只执行一次，客户查询按唯一客户复用，随后按视频严格串行写入。

为控制 Codex 上下文和用量，目录发现与预检结果必须压缩后再返回给模型：只保留候选客户/文件、当前身份、目标 Base/数据表是否可访问、必需字段是否存在和错误摘要；不要把整张表的全部字段定义、权限清单或原始 JSON 注入对话。附件上传也不要回传每个分片的进度明细，只保留文件名、大小、最终状态、记录 ID 和必要错误。

扫描器会等待短暂稳定窗口、检查 2 GB 上限并取得 SHA-256。以规范化路径、字节数和纳秒修改时间命中本地缓存时直接复用指纹；文件变化时重新计算并更新缓存。随后返回每个文件的状态：

- `new`：本地账本无记录，可以继续。
- `planned`：已有占位但没有明确记录 ID；停止并人工核对，不得创建。
- `record_created`：复用账本中的 `record_id`，只上传附件，不再建行。
- `uploaded`：跳过并报告账本中的视频编号和记录 ID。
- `unstable` / `too_large` / `unreadable`：停止整个批次。

同一批次按规范化绝对路径和 SHA-256 去重。不要仅凭 `1.mp4` 等文件名判断重复。

当前版本只使用本机 SQLite 账本防重。

## 2. 预检身份、表结构与客户

全部查询和写入显式使用 `--as user`：

1. `auth status --json --verify` 确认 user 身份有效。
2. `base +base-get`、`base +base-block-list`、两张表的 `base +field-list` 核验真实结构。
3. 确认「关联客户」仍是指向「TTOC客户管理表」的 link，「视频原件（一条视频一个）」仍是 attachment，「视频编号」仍是 auto_number。
4. 有合同编号时在客户表「合同编号」精确搜索，只接受完全相等且唯一的记录。只有客户名时，仅接受唯一且名称一致的结果；本地代号必须先在本机私有配置中绑定到唯一客户记录。
5. 保存客户 `record_id`；关联字段必须写该 ID，禁止写客户名称或合同文本。

共享 Skill 中禁止写入真实客户名、真实合同号或客户缓存。客户名、合同号、客户代号及其 `record_id` 映射只保存在 `%LOCALAPPDATA%\Codex\lark-ttoc-video-intake\config.json`，分发给同事时不得复制该运行配置、账本或日志。

首次使用客户代号时，先用真实客户名或合同号完成一次只读检查，使唯一客户映射缓存到本机；随后绑定代号：

```powershell
python <skill_dir>\scripts\customer_alias.py --target "<已缓存客户名或合同号>" --alias "<本机客户代号>"
```

绑定后，客户目录和日常指令都可只使用该代号。新增代号前必须确认它未指向其他客户；不得把本机配置随 Skill 分发。

身份缺 scope 时按 [飞书 CLI 安装与最小权限授权](references/installation-and-auth.md) 做最小增量授权，不自动切换 bot。

## 3. 执行前清单

形成内部清单：目标 Base/表、合同、客户主称、客户记录 ID、目录、视频数量、文件名、字节数、SHA-256 和本地防重状态。

若用户已明确要求上传且清单无歧义，直接执行；`uploaded` 项只报告不写入。

## 4. 串行创建、上传并写账本

每个视频严格串行。先完成当前文件的回查和账本更新，再处理下一个。

### 新文件 `new`

1. 在任何 Base 写入前预留指纹：

```powershell
python <skill_dir>\scripts\local_intake.py reserve `
  --base-token <base_token> --table-id <video_table_id> --contract <contract> `
  --sha256 <sha256> --size-bytes <bytes> --file-name <name> --source-path <absolute_path>
```

2. 创建只含「关联客户」的记录：

```json
{
  "fldxjbcxXu": [
    { "id": "<customer_record_id>" }
  ]
}
```

```powershell
lark-cli base +record-upsert `
  --base-token <base_token> --table-id <video_table_id> `
  --json '@record-fields.json' --as user --format json
```

只接受 `created=true` 且返回恰好一个明确记录 ID。当前 ID 位于 `data.record.record_id_list[0]`；缺少明确 ID 时停止，不得重试创建。

3. 立即把明确记录 ID 写入账本：

```powershell
python <skill_dir>\scripts\local_intake.py mark-created `
  --base-token <base_token> --table-id <video_table_id> --contract <contract> `
  --sha256 <sha256> --customer-record-id <customer_record_id> --record-id <record_id>
```

账本写入失败时停止，不要继续上传或创建下一条；保留并报告已经创建的记录 ID。

### 已建记录 `record_created`

跳过 reserve 和 record-upsert，直接复用账本中的 `record_id` 上传当前文件。

### 上传与回查

把命令工作目录设为视频所在目录并传相对路径；每条记录只传一个文件：

```powershell
lark-cli base +record-upload-attachment `
  --base-token <base_token> --table-id <video_table_id> `
  --record-id <record_id> --field-id <attachment_field_id> `
  --file "./<file_name>" --as user --json
```

随后用 `base +record-get` 只投影「视频编号」「关联客户」「客户姓名」「视频原件（一条视频一个）」，确认：

- 恰好一个附件。
- 文件名和字节数与扫描结果一致。
- 关联客户与本批次唯一客户一致。

回查成功后标记完成：

```powershell
python <skill_dir>\scripts\local_intake.py mark-uploaded `
  --base-token <base_token> --table-id <video_table_id> --contract <contract> `
  --sha256 <sha256> --record-id <record_id> --video-number <video_number>
```

## 5. 结果交付

上传完成后的回复先列出本轮实际成功上传的客户名及各自条数，再给出总数；手动上传与定时任务通知均适用，不能只报“几位客户、几条视频”。客户名从本轮结果的 `files[].customer` 取得，仅将 `result=uploaded_now` 计入本轮成功数；公司全称含联系人时可使用已返回的联系人名称，同名客户需保留公司名以区分。定时通知可压缩为“客户甲 2 条、客户乙 1 条，共 3 条，全部回查成功”。

跳过、失败或待处理项按客户另列，不计入本轮成功数。没有新增时说明“本轮无新增上传”。真实客户明细只用于本次回复和本机日志，示例与共享 Skill 不保存真实客户资料。

报告每个视频的文件名、视频编号、记录 ID 和状态，并附原 Base 链接。完整 JSON 和 Excel 可读 CSV 日志保存在 `%LOCALAPPDATA%\Codex\lark-ttoc-video-intake\logs`。分别列出：

- 本轮成功上传。
- 已存在并跳过。
- 已建记录、待重试附件。
- 未开始或需要人工核对。

批次 JSON 同时保存飞书命令调用数、失败与自动重试数、阶段耗时、成功附件流量，以及单视频的创建、上传、回查和账本耗时。`run-metrics.csv` 保存批次指标，`video-metrics.csv` 保存单视频指标；旧的 `daily-summary.csv` 保持兼容。

统计一段日期范围时使用本地只读汇总脚本；历史日志继续计入视频数、文件量和运行时长，飞书调用数只统计升级后包含 `metrics` 的日志：

```powershell
python <skill_dir>\scripts\usage_report.py --from 2026-08-25 --to today
```

本统计不包含 Codex Token、套餐额度或飞书平台计费，因为本地日志无法读取这些账户级数据。附件流量按视频原文件字节数计算，不包含协议头和飞书内部附件分片开销。

## 失败与恢复

- 创建明确失败且服务端确认未产生记录：仅可对仍为 `planned` 的指纹运行 `release-planned`，再按新请求重试。
- 创建响应不确定：保留 `planned`，停止并先查 Base；禁止释放或重新创建。
- 创建成功但附件失败：账本保持 `record_created`；重试时只传附件。
- 上传成功但回查或 `mark-uploaded` 失败：报告记录 ID，禁止重新建行；先恢复账本或回查。
- 某个文件失败：停止后续文件，保留已完成结果。
- 不删除失败记录、附件或账本条目，除非用户明确授权且目标唯一。
