# v1.7.0 安装与必要权限

当前首次向导复用 auth_minimal 的一次检查，不再另做一次验证或因未知失败提示重绑。首次登录/确证失效才显式 --reauthorize；网络、格式、表权限问题先诊断。完整部署与其他 Agent 路径见 review-and-portability.md。未增加 scope，未自行管理刷新 Token，不承诺永久免扫码。

## 授权检查保护

默认 auth_minimal --start 检查失败、响应缺字段或身份未验证时停止，不自动扫码。有效 user 仅申请缺少的白名单 scope。先排查网络、CLI/profile切换、应用权限和资源ACL；不重置Secret，不扩大权限。
首次登录或已确认用户授权失效后，向用户说明并执行 auth_minimal --start --reauthorize；二维码及 --complete 流程不变。有效身份不使用此开关。必要审批、授权撤销和有效期限制不能绕过，同事故障需脱敏错误码和缺失权限名称才能确定原因。

## 首选：复制文件夹，由 Agent 完成部署

把整合包中的 `lark-ttoc-video-intake` 文件夹放进当前产品已确认支持的技能目录，保持 `lark-ttoc-video-intake/SKILL.md` 这一层级，不要多套一层文件夹。新建会话，说“配置本机的 TTOC 成片入库”。三个平台共用文件内容，但技能目录由各产品决定；无法发现技能时先确认当前产品版本的技能位置，不重复安装或授权。

Agent 依次处理，不能把检查当成写入验收：

1. 运行 `scripts/run.cmd auth_minimal --start`。若环境已可用，直接沿用下方授权流程；若报 Python/CLI 缺失，才准备运行时，不要重绑应用。
2. Windows x64 缺环境时，告知将从 Python/飞书官方地址下载校验后的独立运行时到本机私有目录；由 Agent 执行包内 `scripts/prepare_runtime.ps1`。此脚本不需要预装 Python/Node.js，不安装 Agent、不登录飞书、不填写路径、不上传视频。`-DryRun` 只输出计划。
3. 脚本受 PowerShell 执行策略约束。遇阻先读 `Get-ExecutionPolicy -List`；有组织策略则停止请 IT 审核。没有组织策略也不可静默放行：用户确认信任未签名包后，才可仅对此子进程使用 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File "<skill_dir>/scripts/prepare_runtime.ps1"`，不改永久策略。下载失败保留错误，不循环尝试或改用未知镜像。
4. 环境就绪后重跑 `auth_minimal --start`。应用尚未配置时才引导官方 `config init` 向导，复用已有应用；Secret 在本机安全输入，不通过聊天索取。需要用户交互时结束本轮，不堵住授权链接。
5. 完成下方最小授权，再询问本人成片根目录及一个完整视频路径示例。用户暂时不提供可停在待配置状态；不得生成制作者路径作为默认值。
6. 只读自检及预览通过后，说明客户和待上传数量，经用户确认首次样本上传。以后直接聊天上传，底层脚本后台执行。

共享包不包含私人配置、客户映射、凭证、账本、日志或视频。同机同一 Windows 用户可复用这些私有数据；不同电脑分别配置。已有环境时不强制运行环境准备脚本，不因为复制了新版技能就重新授权。

## 原则

这是本地成片入库，不是通用飞书助手。已知 Base/table ID，因此不调用 +title-resolve、不申请 search:docs:read（搜索云文档）。
不使用 auth login 默认全域、--domain base/all 或 --recommend。不勾选授权页“同时开通其他领域”。
现有宽权限不会自动撤销；本版只改变新增授权请求，不能保证企业免审批。

## 同事首次安装

另一种可选方式：完整发布包的 Setup.cmd → 选择平台 → 独立运行时/CLI 和 Skill 安装 → 新建 Agent 会话；不是文件夹安装方式的必要前置步骤。
在新会话说“配置本机的 TTOC 成片入库”：应用配置（仅缺少时）→ 七项必要业务授权 → 询问本人根目录及一个完整视频路径示例 → setup_colleague --root ... --layout ... --json → 只读自检 → 预览 → 用户确认首次上传。
可以先安装、稍后再提供路径；没有路径时停止在待配置状态，不写示例根目录、不扫描磁盘。已有配置不重复询问或覆盖。同一 Windows 用户下，各平台共享本机私有运行目录；不同电脑分别配置，不共享凭证或账本。
需 Windows x64、能访问官方下载安装地址、能读本地视频和编辑目标飞书表。
安装器不安装三个智能体产品本身，也不登录它们。Setup.cmd 先检查组织执行策略；若已配置则停止找 IT。未配置时先解释风险并要求输入 Y，确认后只对子安装进程使用临时 Bypass，不设置 CurrentUser/LocalMachine，不写注册表。拒绝或检查失败均停止。后续日常任务走 run.cmd/Python，不再依赖 .ps1。
确认应用尚未配置时由 Agent 引导官方配置向导；新版 onboard 不再在未知身份错误时引导重绑。已有应用复用 App ID/Secret；不要为 OAuth/表权限失败重绑。
Secret 只在本机密码输入入口填写，不发到对话、日志或发布包。星号是掩码，不能按星号个数判断输入长度。

## 七项 scope（CLI 1.0.100 对应的既有预检及上传流程）

| scope | 原因 |
|---|---|
| base:app:read | 读取并核验目标 Base |
| base:block:read | 核验 Base 中的数据表 |
| base:field:read | 核验关联、附件及完成日期等字段 |
| base:record:read | 查询客户，回查视频记录 |
| base:record:create | 每条成片创建一行 |
| base:record:update | 更新记录并挂载附件 |
| docs:document.media:upload | 上传视频附件素材，不是云文档搜索 |

该集合是当前脚本/CLI 路线需要的七项业务权限，CLI 还会为登录续期自动加入 offline_access；不是对所有飞书接口的通用“最少权限”承诺。
官方源码：[附件上传](https://github.com/larksuite/cli/blob/v1.0.96/shortcuts/base/record_upload_attachment.go)、[记录写入](https://github.com/larksuite/cli/blob/v1.0.96/shortcuts/base/record_upsert.go)、[标题搜索](https://github.com/larksuite/cli/blob/v1.0.96/shortcuts/base/base_resolve.go)。
必要 scope 若受企业审批，必须审批；不改用别人身份、不切 bot 绕过。

## Agent 分两轮授权（不要等待网页造成卡住）

先运行本技能 scripts/run.cmd auth_minimal --start。
脚本先静默检查身份和七项 scope；已满足直接返回 already_authorized。
需授权时先返回原样 URL/device_code，不等待二维码。先向用户显示可点击的原样链接，再单独运行 scripts/run.cmd auth_minimal --qrcode "<原样URL>"，将返回的本地图片直接展示（不要仅发图片文件路径）。二维码失败/超时不影响已经拿到的链接，明确提示直接用链接。展示后结束本轮。
用户确认完成后运行 scripts/run.cmd auth_minimal --complete "<本轮device_code>"，再 self_check --json。
不得修改 URL、复用过期 code、反复轮询或把 code 放进共享文件。

## 首次安装没有弹出授权入口

- install.ps1/install_or_update.py 只安装技能文件，不执行用户授权。安装结束后由 Agent 运行上述 --start 流程，不能说部署全部完成。
- v1.6.3 的 Setup.cmd 默认只安装，不启动授权或询问目录，这是正常的待配置状态。新建 Agent 会话后按上述流程继续；管理员显式运行 setup.ps1 -Authorize 才启动终端交互授权向导。
- 若只提供了 Skill 文件夹、没运行完整安装包，先检查 CLI/应用配置，再发起授权。不能假设复制文件就自动出现二维码。
- 向导先打印链接并尝试打开浏览器，再生成并尝试打开二维码图片。浏览器/图片未弹出时仍可复制已显示的链接；二维码不是必须完成的第二次授权。
- 状态检查通过且七项权限齐全时，会明确提示“登录有效，无需再次扫码”和用户姓名；否则必须显示待授权入口或明确错误。
- 网络失败、未配置应用、未返回链接/会话编号，都不算授权成功。不通过反复重绑 App ID/Secret 解决。
- 本版已模拟测试上述显示与失败分支；同事实际机器的故障原因仍需其当次输出确认。

已装 Python 的其他环境可等价运行 scripts/auth_minimal.py。已有独立运行时需单独升级便携 CLI 时，可运行 `prepare_runtime.ps1 -UpgradeCli`（带官方 SHA-256 校验与旧版 `.bak` 备份）。
普通上传仅静默检查有效身份，不应每次扫码。缺失必要权限时增补本集合，不扩大到搜索/通讯录/消息/邮箱/会议等。
若 CLI 升级改变 scope，先检查该版本的原子命令定义；不要盲目扩权限。

## 三层问题分开排查

1. 应用凭证：只有明确凭证无效才修复 App ID/Secret；缺权限不是凭证无效。
2. 用户授权：user 身份缺失、过期或缺 scope，才发起最小授权；核对实际操作者身份。
3. 资源权限：当前 user 必须能访问客户表及编辑视频记录；由 Base 管理员处理，重新登录不会自动获得权限。

搜索权限旧页面仍出现时，关闭旧授权页，改由本版 auth_minimal 生成新请求。不要重复重置 Secret。
CLI 通用绑定提示即使建议 auth login --recommend，也不能用于本技能；返回本页的 auth_minimal 入口，不为上传扩大授权范围。
首次跑通授权后还应先预览一个明确客户目录，再经同事明确要求上传一个样本。
授权完成不等于写入已经验证；只读自检也不证明有全部写入权限。
