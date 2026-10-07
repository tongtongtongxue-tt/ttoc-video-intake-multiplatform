# 安全说明

本仓库必须保持私有，因为它包含企业内部飞书 Base 结构和自动写入流程。

## 禁止提交

- 飞书 App Secret、user access token、refresh token。
- `%LOCALAPPDATA%\Codex\lark-ttoc-video-intake` 下的任何文件。
- 客户名与合同编号映射、SQLite 防重账本、上传日志。
- 视频、二维码、授权截图和本地路径盘目录清单。

发现凭证被提交后，应立即撤销或轮换凭证，并从 Git 历史中清除；仅删除最新提交中的文件不足以消除泄露。

## 权限原则

- 仓库成员只授予需要维护或安装 Skill 的同事。
- 飞书授权只申请 Base 入库所需的最小权限。
- GitHub 仓库权限与飞书 Base 权限分别管理；获得仓库访问权不等于获得生产 Base 写入权。
