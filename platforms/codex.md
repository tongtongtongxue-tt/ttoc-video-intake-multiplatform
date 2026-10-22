# Codex

推荐完整包 Setup.cmd 选择 Codex，新会话加载。
新安装用户路径为 ~/.agents/skills/lark-ttoc-video-intake；已存在的 ~/.codex/skills（或 CODEX_HOME/skills）旧版会原位更新，避免另造旧副本。
项目安装：install.ps1 -Platform codex -Scope project -ProjectRoot "<项目目录>"，落入 .agents/skills。
若新旧路径同时有副本，应先检查由哪个加载，不擅自删除。
使用 $lark-ttoc-video-intake，或直接说“检查今天的新视频”。
云端/只聊天环境不能自动读取本地硬盘，需要具备本地文件和命令执行能力的客户端。
[官方 Skills](https://developers.openai.com/codex/skills/)
