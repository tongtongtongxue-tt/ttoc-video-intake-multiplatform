# Claude Code

## 用户级安装

```powershell
.\install.ps1 -Platform claude-code
```

安装位置：

```text
%USERPROFILE%\.claude\skills\lark-ttoc-video-intake
```

项目级安装使用 `.claude\skills\lark-ttoc-video-intake`。

新建 Claude Code 会话后，可以输入 `/lark-ttoc-video-intake`，也可以自然语言说“上传今天的视频”。本地 Skill 只适用于能够访问视频路径盘并执行 Python 与飞书 CLI 的 Claude Code 会话；纯云端会话无法直接读取本机 F 盘。
