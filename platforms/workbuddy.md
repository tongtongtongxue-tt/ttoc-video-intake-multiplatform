# WorkBuddy（适配待实机验收）

使用完整 skill-folder.zip，在“技能 → 添加技能 → 上传技能”导入；不是仅上传 SKILL.md。官方说明：https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market

导入后新建任务：“配置本机 TTOC 成片入库，保留已有授权，先询问我的成片路径并预览。”按技能内安装授权参考准备缺失环境，不要求同事手动打开 CMD。

若由本地 Agent 使用更新器，必须先核实当前版本的技能目录，使用 `--platform workbuddy --destination <经核实的目录/lark-ttoc-video-intake>`，先 dry-run。不默认写入猜测的产品目录，不自动安装到所有 Agent。官方对话安装仅支持市场技能，任意 GitHub 链接能否导入需实际确认。

此版本只完成包结构及显式目录适配；需一位同事验证本地执行、身份、预览、一个批准样本上传和更新保留配置，才能标为验收通过。
