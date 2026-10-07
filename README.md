# TTOC 视频发布记录入库 Skill

将本地路径盘中的成片按客户和日期扫描，逐条写入飞书多维表格“视频发布记录”，并使用本机 SHA-256 账本防止重复上传。

同一套核心 Skill 支持：

- Codex
- Google Antigravity IDE 与 Antigravity CLI
- Claude Code

三个平台共用上传、防重、日志和飞书身份逻辑，只改变 Skill 的安装位置。日常使用者不需要打开 CMD，直接向智能体说“检查今天的新视频”或“上传今天的视频”。

## 安全边界

本仓库包含企业内部飞书 Base 结构，只应保存在企业私有 GitHub 仓库。严禁提交：

- App Secret、access token、refresh token 或任何登录凭证。
- 本机 `config.json`、客户映射、防重账本或日志。
- 真实客户文件夹、合同资料和视频文件。

仓库的 `.gitignore` 已拦截常见凭证、运行数据和视频格式，但提交前仍须执行敏感信息扫描。

## 环境要求

- Windows 10/11。
- Python 3.10 或更高版本。
- Node.js 与 npm/npx。
- 飞书 CLI：`npx @larksuite/cli@latest install`。
- 当前 Windows 用户能访问成片路径盘，并拥有目标飞书 Base 的权限。

## 一次安装三个平台

在仓库目录运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Platform all
```

也可以只安装一个平台：

```powershell
.\install.ps1 -Platform codex
.\install.ps1 -Platform antigravity
.\install.ps1 -Platform claude-code
```

安装完成后新建对应平台会话，然后说：

```text
配置 TTOC 成片路径
检查飞书上传环境
检查今天的新视频
上传今天的视频
```

飞书应用凭证和 user 身份只在首次配置或明确失效时重新授权；每次上传前的 `auth status --verify` 只是静默校验。

## 项目级安装

```powershell
.\install.ps1 -Platform codex -Scope project -ProjectRoot "D:\项目目录"
.\install.ps1 -Platform antigravity -Scope project -ProjectRoot "D:\项目目录"
.\install.ps1 -Platform claude-code -Scope project -ProjectRoot "D:\项目目录"
```

## 更新

1. 从私有 GitHub 仓库执行 `git pull`，或下载最新 Release。
2. 再次运行相同的 `install.ps1` 命令。
3. 安装器先校验版本和 Python 语法，再备份旧版并替换代码。
4. 新建平台会话加载新版。
5. 说“检查飞书上传环境”；身份有效时不会重新授权。

更新不会覆盖本机成片路径、客户映射、防重账本、日志或飞书登录。

## 平台说明

- [Codex 安装与使用](platforms/codex.md)
- [Antigravity 安装与使用](platforms/antigravity.md)
- [Claude Code 安装与使用](platforms/claude-code.md)

官方格式依据：[OpenAI Agent Skills](https://developers.openai.com/api/docs/guides/tools-skills)、[Antigravity Agent Skills](https://antigravity.google/docs/skills?app=antigravity-ide)、[Claude Code Skills](https://code.claude.com/docs/en/skills)。

## 目录结构

```text
.
├─ plugin.json
├─ install.ps1
├─ platforms/
│  ├─ codex.md
│  ├─ antigravity.md
│  └─ claude-code.md
└─ skills/
   └─ lark-ttoc-video-intake/
      ├─ SKILL.md
      ├─ VERSION
      ├─ agents/
      ├─ references/
      └─ scripts/
```
