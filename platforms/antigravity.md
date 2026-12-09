# Antigravity

推荐完整包 Setup.cmd 选择 Antigravity，同时安装 IDE/App 与 CLI 的技能目录。
IDE/App：~/.gemini/config/skills/lark-ttoc-video-intake
CLI：~/.gemini/antigravity-cli/skills/lark-ttoc-video-intake
项目级：.agents/skills/lark-ttoc-video-intake（Antigravity 中项目级优先级高于全局 `~/.gemini/config/skills/`；同步更新时推荐 `install_or_update.py --all-installed --workspace <项目目录>` 或 `install.ps1 -SyncInstalled -ProjectRoot <项目目录>`）。
安装后新建会话；要求客户端有本地文件和命令执行权限，不是仅把文件附在对话中。
核心上传程序和个人运行数据与同机其他平台共用；不能同时启动多任务绕过锁。
[官方 Skills](https://antigravity.google/docs/skills)
