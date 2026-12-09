---
name: lark-ttoc-video-intake
description: 上传本地成片到 Koala Global 视频发布记录；支持个人目录模板、客户/合同定位、本地防重、补传、安装配置与用量统计。不处理机器人聊天附件。
---

# TTOC 成片入库 v1.7.0

单仓单源统一多 Agent 技能内容，保留现有上传架构；新增 `800030302` 瞬时分片门控重试、多日区间（`--from`/`--to`）、可选文件夹日期写入「成片完成时间」（`--align-folder-date`）、多平台一键同步更新（`--all-installed`）及内置飞书 CLI `v1.0.100`。具体边界见 references/review-and-portability.md。不主动上传、发布或重新授权来验收更新。

## 文件夹安装与首次使用
同一个完整 `lark-ttoc-video-intake` 文件夹可放入当前 Agent 的技能目录；不能只复制 SKILL.md。首次配置先读 references/installation-and-auth.md：检查环境，缺运行时由 Agent 使用包内 prepare_runtime.ps1 准备，再引导最小飞书授权、本人路径配置和预览。安装文件不等于已授权或已可上传；用户可以稍后提供路径。已有环境和配置直接复用，普通上传不重复安装。

## 固定入口（支持本地执行的 Agent 共用）
不要逐条拼飞书命令或重新编写上传程序。核心脚本完成客户核验、文件稳定性、SHA-256、防重、建行、附件上传和回查。用户只需提供客户/路径/日期；有歧义就问，不猜客户。

Windows：从本 SKILL.md 的实际目录定位 scripts/run.cmd（绝对路径），后台运行：
```powershell
& "<skill_dir>/scripts/run.cmd" batch_intake --date 2026-10-21 --commit --summary-only
```
日期是示例；使用用户指定日期，否则使用客户端 Asia/Shanghai 当天日期。
其他环境已有 Python 3.10+ 和飞书 CLI 时可运行同目录 batch_intake.py；macOS/Linux 暂无自动环境安装器，不能声称已验证。

| 用户意图 | 任务及参数 |
|---|---|
| 上传、入库、新视频 | batch_intake --date YYYY-MM-DD --commit --summary-only |
| 检查/预览新视频 | 同上，去掉 --commit |
| 多日区间检查或上传（最多 31 天） | batch_intake --from YYYY-MM-DD --to YYYY-MM-DD [--commit] --summary-only（共享一次预检与统一 review.token） |
| 补传时把文件夹日期写入「成片完成时间」 | 追加 --align-folder-date（默认关闭，仅在用户明确要求对齐完成日期时启用） |
| 指定客户和明确成片文件夹 | 增加 --customer "<客户名/合同/代号>" --folder "<完整绝对目录>"；须位于本人配置根目录内 |
| 指定客户，不指定路径 | 增加 --customer "<客户目录名/已缓存客户标识>"；找不到就询问完整路径，不扩大扫描范围 |
| 继续/补传 | 沿用上一失败批次日期，成功项跳过；不得误换成今天 |
| 自检 | self_check --json（只读） |
| 用量统计 | usage_report --from YYYY-MM-DD --to YYYY-MM-DD |
| 初次配置/重绑/权限 | 先读 references/installation-and-auth.md |
| 更新技能 | 先读 references/daily-use-and-update.md；保留个人配置、凭证和账本 |

日常不要求读取源码、全部 Base 字段、其他 lark-* 技能或历史日志。诊断/改原子命令时才读取已安装的 lark-shared、lark-base 与对应官方 reference；恢复与人工核对读 references/advanced-workflow.md。

## 异常时的固定动作
- `customer_name_review_required`：展示本地名称、运营系统候选姓名及合同；用户修正目录或输入后重新预览。候选不是匹配，不自动改名、关联或缓存。仅覆盖内置/个人配置字组的单字差异，不宣称任意同音字均可识别。
- `batch_review_required`：展示 report_path 明细及 review 的数量/大小警告，结束本轮等待用户确认。用户确认该清单后，沿用原日期/客户/路径并追加 `--approve-review <原样review.token>`；不得自行生成或自动接受 token。
- `review_changed`：旧确认失效，重新展示清单并征求确认，不能直接换成新 token 重试。
- 用户先要求审查再确认上传时，也附上那次预览的 review.token，防止新增文件混入。普通正常批次仍一句话上传。
- 授权或网络错误：停止并读安装授权参考，不自动重登/重绑，不开第二个上传任务。
- 默认单次日期批次待处理视频超过 30 条需确认；大小阈值由用户配置，不自行推断素材。素材目录排除和文件稳定性检查继续执行。

## 首次路径配置
安装与个人配置分开：Setup.cmd 默认只装环境和技能，不要求提供根目录或登录飞书。首次说“配置成片入库”时，先读 references/installation-and-auth.md 完成必要授权，再询问下面两项；用户已有路径信息可直接保留用于下一步，不能要求重复提供。用户暂时没有目录就暂停配置，不猜盘符。
直接要求上传但脚本返回缺少配置时，转入上述引导；配置、授权和只读自检完成后先展示预览，请用户确认首次样本上传。不要把已安装说成已能上传。日常已有配置不重复走安装流程。
不得继承制作者盘符。必须先问同事：
1. 自己的成片根目录；
2. 一个完整示例路径，或选择下面的目录模板。

推荐专用成片根目录，不混放拍摄素材；首次配置可询问通常每日数量与异常大小阈值，不强制填写、不改用户已有目录。跨 Agent 安装读 references/review-and-portability.md；未验证产品先核实本地执行能力及技能入口。

支持 `{customer}/{date}`、`{date}/{customer}`、`{customer}/{country}/{date}`、`{customer}/{date}/成片`；
还可使用最多 6 层、包含一个客户与一个日期占位符的固定模板。国家层只决定路径，不推断或改写运营系统字段。多个国家目录允许合并扫描；同层两个日期目录同时匹配则停止消歧。详见 references/local-folder-rules.md。

```powershell
& "<skill_dir>/scripts/run.cmd" setup_colleague --root "<同事自己的根目录>" --layout "{date}/{customer}" --json
```
旧配置缺 layout 时继续按客户/日期工作；更新不覆盖个人路径、客户映射、账本、凭证。
不扫描整个硬盘、不递归历史目录、不遍历目录联接；路径异常先报错。

成片与素材隔离：任一目录层级名称含“素材”均排除，不审查、不统计、不上传，包括“11.19素材”“11.19 素材”。日期层只匹配纯日期名称（如“11.19”“2026-11-19”），不从“日期+文字”提取日期。显式指定素材目录也拒绝。不得因此删除本地素材、历史账本或已有飞书记录。

## 权限与身份
v1.6.7：默认 auth_minimal --start 检查失败时停止，不把网络异常当作需要扫码；有效 user 仅增补缺失的白名单权限。首次登录或已确认用户授权失效时，说明原因后执行 auth_minimal --start --reauthorize，再按原二维码和 --complete 流程完成。未知错误或资源ACL不足不得使用该开关；不得承诺永久免扫码。
固定 Base/table ID 已在脚本中提供，不按标题搜索运营系统，禁止为本流程调用 +title-resolve。
首次或明确失效时运行 auth_minimal --start，只申请固定的 7 项 scope，不用 --domain base/all 或 --recommend。
首次部署不能把“技能文件已安装”当作“已授权”。--start 返回等待授权时，先展示原样链接，再单独运行 auth_minimal --qrcode "<原样URL>" 并展示二维码图片；二维码失败仍保留链接。结束本轮，用户确认后才 --complete。仅已验证的 already_authorized 可明确提示无需扫码；没有链接且未验证登录时须报告未完成，不能静默结束。
有效身份不重新授权；缺单项 scope 只增补必要项；不重置 Secret，不从 user 切换 bot。
网页确认、必要管理员审批及目标表可编辑权限不能绕过。缺权限时结束上传并清楚报告是哪一层。

## 不变的安全与恢复规则
- 用户明确要求上传才加 --commit；检查只读。每个视频一条记录，关联字段写真实客户 record_id。
- 完成整批预检才开始写入；客户不唯一、日期歧义、planned、文件不稳定或字段变化均停止。
- 已上传跳过；record_created 复用原记录。建行后若附件上传偶发 `800030302 (not_found)`，脚本自动退避并先回查原记录（确认客户一致且附件为空）再有限重试，绝不重复建行；其他错误立即停止后续文件。
- 回查不确定时先核实已有记录，禁止盲目重传附件。异常修复用 advanced-workflow.md。
- 返回 already_running 时不要绕过锁，不启动第二任务。
- 不删除本地视频、云端记录、账本或客户数据。安装/更新不复制私有运行数据。

## 返回结果与节省用量
优先 --summary-only；按 by_customer 列本轮 uploaded_now、跳过、失败、未开始，附 report_path 明细链接与 Base 链接。
空任务明确说无新增。failed/new/record_created 不能算成功。
在等待执行时，不反复读取全量日志或重扫盘。需要进度时仅取必要摘要。
日志统计 CLI 调用、流量、耗时，不代表模型 Token 或套餐费用；不承诺任何模型相同速度/准确率或零用量。
完整文件名、record_id 和视频编号在本机报告中，用户需要时读取；共享示例不写真实客户信息。
