# 飞书 CLI 安装与最小权限授权

本流程用于给新同事、新电脑配置 TTOC 本地成片入库。目标是把“应用凭证配置”“用户授权”“Base 资源权限”分开处理，避免反复重绑 App ID/App Secret。

## 1. 分发边界

只把企业私有 GitHub 仓库或完整的 `lark-ttoc-video-intake` Skill 发布包交给同事，禁止同时复制以下本机运行数据：

```text
%LOCALAPPDATA%\Codex\lark-ttoc-video-intake
```

该目录可能包含个人根路径、真实客户映射、防重账本和运行日志。每位同事必须在自己的电脑重新生成。

最短安装顺序：

1. 在仓库根目录使用 `install.ps1` 安装到 Codex、Antigravity 或 Claude Code；安装目标见仓库 `platforms` 目录。
2. 重新打开所选平台，在新会话中说“配置 TTOC 成片路径”，由 Agent 引导选择并准备本机成片根目录。
3. 在同一任务中说“检查飞书上传环境”。Agent 只在 CLI 缺失时安装 CLI，只在应用凭证尚未配置时配置一次，只在 user 身份无效时完成一次 Base 最小授权。
4. 自检通过后，先说“检查今天的新视频”，确认无误后再说“上传今天的视频”。

没有智能体可用时，才使用 `setup_colleague.cmd`、`self_check.cmd` 等双击入口作为备用方式。日常上传不要求同事打开 CMD。

更新已有安装时重新拉取企业私有 GitHub 仓库并运行根目录 `install.ps1`。更新器校验版本和脚本后，只替换 Skill 代码；个人路径、客户映射、防重账本、日志及飞书凭证不在 Skill 目录中，因此不会被覆盖。旧代码保存在对应平台的 `skill-backups`；安装中断时恢复旧版本。

## 2. 安装 CLI

```powershell
npx @larksuite/cli@latest install
```

Windows PowerShell 若因执行策略无法加载 `lark-cli.ps1`，使用同目录的 `lark-cli.cmd`，不要通过关闭系统安全策略解决。

## 3. 选择本人路径并初始化

让实际使用者先准备一个空间充足、长期固定且可读写的目录。推荐使用数据盘，例如：

```text
D:\TTOC成片
E:\TTOC成片
```

不要默认使用 C 盘，不要照抄技能制作者或其他同事的盘符，也不要使用会频繁断开的临时移动盘。目录结构保持 `<成片根目录>\<客户标识>\<日期>\<视频>`。

Windows 最简方式是双击：

```text
scripts\setup_colleague.cmd
```

也可以运行交互式向导：

```powershell
python <skill_dir>\scripts\setup_colleague.py
```

向导只创建这台电脑的路径配置，不配置或保存 App Secret。配置已经存在时不会覆盖。

## 4. 只配置一次应用凭证

首次配置：

```powershell
lark-cli config init --new
```

使用既有飞书应用时选择手动输入现有 App ID 和 App Secret。配置完成后，不再因为 OAuth 授权失败、缺少 scope 或 Base 无访问权限而重复运行 `config init --new`，也不重置 App Secret。

Secret 输入属于密码框：终端只显示一个 `*`、多个星号或完全不回显都可能是正常掩码；以配置验证结果为准，禁止把屏幕上的星号数量当成 Secret 长度。

## 5. 首次授权只申请 Base 域

TTOC 不使用 CLI 通用快速开始里的 `auth login --recommend`，也不使用 `--domain all`。它们会请求与当前入库无关的常用权限。

使用 split-flow 发起最小授权：

```powershell
lark-cli auth login --domain base --no-wait --json
```

Agent 从返回中取得原样 `verification_url` 和 `device_code`，生成二维码并把链接与二维码交给用户；用户完成网页操作后，Agent 在下一轮执行：

```powershell
lark-cli auth login --device-code <device_code>
```

不得缓存或复用过期的链接和 device code。

## 6. 网页授权页判断

在“确定开通并授权以下权限吗”页面：

- 保持“一并开通并授权消息与群组、通讯录、云空间、文档、多维表格、幻灯片、妙记、邮箱、应用的权限（部分需审核）”复选框未勾选。
- 不为 TTOC 前期流程开通任务、任务清单、企业邮箱、妙记等权限。
- 若这些无关权限已出现在上方“需审核权限”列表，说明本轮请求范围过大。取消或关闭该授权页，重新运行 `auth login --domain base --no-wait --json` 生成新链接。
- 不通过重填 App ID/App Secret 修复这一问题；凭证配置与授权范围是两个独立层级。

## 7. 验证身份

完成 device flow 后运行：

```powershell
lark-cli auth status --json --verify
```

必须确认：

- `verified=true`。
- `identities.user.status` 有效。
- 当前 user 的姓名和 open_id 属于实际操作者。

所有 TTOC 查询和写入继续显式带 `--as user`，不自动切换 bot。

验证成功后，飞书 CLI 会在当前 Windows 用户下保存登录状态。之后每次上传只静默运行上述状态验证：

- 验证仍有效：直接上传，禁止再次展示授权链接或二维码。
- 明确过期、被撤销或 user 身份不存在：发起一次新的 Base 最小授权。
- 缺 scope：只增补缺失 scope，不重配应用凭证。
- Base 无权访问：联系 Base 管理员处理资源权限，不重新登录。

因此“每次上传前检查身份”不等于“每次上传都授权”。若同一台电脑、同一 Windows 账号仍然每次要求授权，应先检查 CLI 凭证保存目录、是否换了 Windows 账号、是否有清理软件删除凭证；禁止用反复重置 Secret 作为解决办法。

## 8. 只按真实缺口增量授权

运行 TTOC 预检。若 CLI 返回 `missing_scopes`，只选择错误列出的一个可满足 scope，重新发起：

```powershell
lark-cli auth login --scope "<missing_scope>" --no-wait --json
```

完成授权后使用原 user 身份重试。不要为了省步骤改成 `--recommend` 或 `--domain all`。

权限问题按三层判断：

1. 凭证无效：只有明确返回 App ID/App Secret 校验失败时才重新配置凭证。
2. 缺少 scope：按 `missing_scopes` 做最小增量授权；需要后台开通时使用错误中的原始 `console_url`。
3. Base 资源 ACL：让 Base 所有者给当前 user 访问「Koala Global 运营系统」及目标表的权限；不重置凭证、不换 bot 绕过。

## 9. 入库前验证

至少验证当前 user 能读取：

- Base `Koala Global 运营系统`。
- 「视频发布记录」。
- 「TTOC客户管理表」。
- 两张表的字段结构与一条已知记录。

验证通过后再执行 `batch_intake.py --date today --commit`。授权页通过不等于资源权限已经正确，必须以 Base 预检结果为准。

## 10. 日常使用入口

完成以上首次配置后，同事直接在当前智能体中说：

- “检查今天的新视频”——只预览，不上传。
- “上传今天的视频”——上传当天全部唯一匹配的新视频。
- “上传客户代号A 9.30 的视频”——上传指定客户和日期。
- “统计本月上传情况”——只读汇总本机日志。

Agent 在后台执行命令，只向同事显示客户、视频数量、成功/跳过/失败、视频编号和记录 ID，不展示附件分片或大段 CLI 原始输出。
