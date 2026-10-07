# Koala Global 字段映射

本映射于 2026-08-15 使用 user 身份从生产 Base 只读核验。每次写入前用真实返回确认关键字段仍一致。

## Base

- 名称：`Koala Global 运营系统`
- URL：`https://mxv5aczfgao.feishu.cn/base/KVpvbBlL4aOepUsoyoscwyZZnMe?table=tblLZArVLQYN1sCN&view=vewaR5wrjM`
- Base token：`KVpvbBlL4aOepUsoyoscwyZZnMe`
- 时区：`Asia/Shanghai`
- 高级权限：已开启；当前 user 可读写记录

## 视频发布记录

- Table ID：`tblLZArVLQYN1sCN`
- 目标视图：`成片上传表（摄制）`
- View ID：`vewaR5wrjM`
- API 在表级创建记录，记录按视图规则显示。

| 字段 | Field ID | 类型 | 用法 |
| --- | --- | --- | --- |
| 视频编号 | `fld3sJtgIJ` | `auto_number` | 系统生成 `KLFvxxx`，禁止写入 |
| 关联客户 | `fldxjbcxXu` | `link` | 写客户表的 `record_id` 数组 |
| 视频原件（一条视频一个） | `fldCPd7OpG` | `attachment` | 使用附件上传命令，每条记录一个文件 |
| 客户姓名 | `fldKUXxWp9` | `lookup` | 回查展示，禁止写入 |
| 成片完成时间 | `fldwKWYTeV` | `datetime` | 默认取记录创建时间，无需写入 |

「关联客户」指向 `TTOC客户管理表`，目标 Table ID 为 `tbll2kp7VV9XWnUh`。

## TTOC客户管理表

- Table ID：`tbll2kp7VV9XWnUh`

| 字段 | Field ID | 类型 | 用法 |
| --- | --- | --- | --- |
| 合同编号 | `fldcPu0Opk` | `text` | 首选唯一定位条件，要求完全相等 |
| 客户主称 | `fldFhnsI6Z` | `lookup` | 客户名搜索和交叉核对 |

## 身份与权限状态

### Codex 本地 user

- 当前已验证可读取客户、创建视频记录并上传附件。
- 默认使用 `--as user`。

### 飞书应用 bot

- 应用名称：`codex.`
- App ID：`cli_aaf545dc24b8dd14`
- 当前只能读取 Base 内 3 张表，尚看不到 `视频发布记录`。
- 在 Base 所有者或管理员授予目标表的高级权限前，不得用于生产入库。
- 启用条件：`base +base-block-list --as bot` 同时返回 `tbll2kp7VV9XWnUh` 与 `tblLZArVLQYN1sCN`，并通过字段和已知记录只读测试。

本地 user 工作流至少需要 Base 元数据、表、字段、记录读取，记录创建/更新和附件上传相关权限。bot 部署时给应用开通等价权限，并授予目标 Base 的资源级高级权限。下载飞书聊天附件时，再按 `lark-im` 返回的缺失 scope 做最小增量授权，不要预先猜测。
