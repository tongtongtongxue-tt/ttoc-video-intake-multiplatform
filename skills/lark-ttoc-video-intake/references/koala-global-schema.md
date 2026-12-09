# Koala Global 字段映射

本映射于 2026-08-15 使用 user 身份从生产 Base 只读核验。每次写入前用真实返回确认关键字段仍一致。

## Base

- 名称：`Koala Global 运营系统`
- URL：`https://mxv5aczfgao.feishu.cn/base/KVpvbBlL4aOepUsoyoscwyZZnMe?table=tblLZArVLQYN1sCN&view=vewaR5wrjM`
- Base token：`KVpvbBlL4aOepUsoyoscwyZZnMe`
- 时区：`Asia/Shanghai`
- 权限状态以实际操作者的本轮预检为准；不要继承制作者曾经成功的结论。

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
| 成片完成时间 | `fldwKWYTeV` | `datetime` | 可写日期时间字段，默认取记录创建时间；仅当用户显式开启 `--align-folder-date`（或个人配置 `align_folder_date: true`）时，在建行 JSON 中同步写入 `YYYY-MM-DD 00:00` 并在回查中核验 |

「关联客户」指向 `TTOC客户管理表`，目标 Table ID 为 `tbll2kp7VV9XWnUh`。

## TTOC客户管理表

- Table ID：`tbll2kp7VV9XWnUh`

| 字段 | Field ID | 类型 | 用法 |
| --- | --- | --- | --- |
| 合同编号 | `fldcPu0Opk` | `text` | 首选唯一定位条件，要求完全相等 |
| 客户主称 | `fldFhnsI6Z` | `lookup` | 客户名搜索和交叉核对 |

## 身份与权限

全部查询与写入明确 --as user。每位同事分别登录并获得目标表资源权限；共享技能不携带制作者 App ID、Secret 或授权状态。
必要 scope 见 [安装与授权](installation-and-auth.md)。本版不部署机器人，不申请聊天附件或消息权限。
