# 故障恢复与原子流程（非日常入口）

日常直接运行 batch_intake，不为每个视频重新手写命令。仅诊断/恢复时读本文件与 [字段映射](koala-global-schema.md)。
授权问题读 [最小权限](installation-and-auth.md)，目录问题读 [模板规则](local-folder-rules.md)，运行数据位置读 [配置说明](v1.1-config.md)。

## 不变的上传事务

扫描模板指定日期 → 文件稳定性/大小/指纹 → 本地账本 → 本人身份/表字段/客户唯一性整批预检 → reserve → 建行 → mark-created → 上传一个附件 → 回查关联客户/附件名/字节数 → mark-uploaded → 本机日志。

- 一个视频一条记录，关联字段写客户 record_id 而非名字/合同文本。
- 查询/写入都明确 --as user，目标固定 Base/table，不按标题搜索。
- 本地锁 already_running 时不绕过。
- 任一预检问题阻止整批写入；单文件运行失败停止后续。
- --date 用于目录筛选；本版建行只写关联客户，不应声称自动填写“成片完成时间”。用户另有字段写入要求时需核验字段并单独处理，不能用目录日期冒充写入成功。
- 文件在扫描后发生变化应停止，不传可能仍在导出的成片。

## 账本状态

| 状态 | 行为 |
|---|---|
| new | 先 reserve，再创建 |
| planned | 不确定是否建过，停止人工核查，不再建 |
| record_created | 复用 record_id，先回查再决定是否上传 |
| uploaded | 跳过，不新增行/附件 |
| unstable/too_large/unreadable | 整批停止预检 |

record_created 恢复必须先核验关联客户：
- 附件已恰好一个、文件名/字节数匹配：确认成功后恢复账本，记 recovered_verified，不算本轮新上传。
- 无附件：在原行上传，再回查。
- 有其他附件或关联不一致：停止人工核查，不覆盖。
创建响应超时或无明确 record_id：保留 planned，先检查云端，禁止盲目重试。
远端附件名/大小核对不是远端内容 SHA-256 验证，不夸大保证。

## 原子工具的范围

local_intake.py 支持 scan/reserve/mark-created/mark-uploaded/release-planned；使用前查该命令 --help，不能照抄旧参数。
其 --root 自动目录定位是旧客户/日期规则；新目录模板走 batch_intake/folder_layout。恢复指定文件夹可使用 scan --folder。
只有明确确认服务端没建行，且用户要求恢复时才释放 planned。任何创建成功但本地写账本失败，都先报告 record_id，不继续。
不得为了“清理错误”删除视频、行或账本；需另行明确授权。
本地防重按合同和 SHA-256；没有全局 Base 防重字段/跨电脑锁。

## 最小输出与审计

终端优先 --summary-only，按客户列本轮新上传、已有跳过、恢复确认、失败和未开始；不能把 recovered_verified/record_created 当 uploaded_now。
完整 JSON/CSV 保存在私有运行目录 logs，用户需要再查具体文件名、记录 ID、视频编号。
用量脚本是 CLI 调用、原文件字节、耗时统计，不是模型 Token 或平台账单。
