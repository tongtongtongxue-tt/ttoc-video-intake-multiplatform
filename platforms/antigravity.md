# Google Antigravity

## 用户级安装

```powershell
.\install.ps1 -Platform antigravity
```

安装器同时覆盖：

- Antigravity IDE：`%USERPROFILE%\.gemini\config\skills\lark-ttoc-video-intake`
- Antigravity CLI：`%USERPROFILE%\.gemini\antigravity-cli\skills\lark-ttoc-video-intake`

项目级安装使用 `.agents\skills\lark-ttoc-video-intake`。

重启或新建 Antigravity 会话后，可以直接输入 `/lark-ttoc-video-intake`，也可以自然语言说“上传今天的视频”。必须允许该项目访问本机成片路径盘并执行 Python 与飞书 CLI。
