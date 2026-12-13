# 交付约定

## 体积

`SIZE-014`：单个交付文件不超过 **200 KB**（204800 字节）。超过就拆文件或换压缩方案，不要靠调大阈值过关。

为什么是这个数：这类交付物多是单文件 HTML / 单脚本，超过 200 KB 通常说明把资源内联进了不该内联的地方（大图、字体、整段第三方库）。真需要大文件就走制品仓库，别塞进补丁。

检查：

```powershell
Get-Item .\index.html | ForEach-Object { "{0} KB" -f [math]::Round($_.Length/1KB,1) }
```

## 说明同步

`DOC-015`：`target.files` 里出现 `aipc.json` 时，同批必须包含 `README.md` 或 `docs/` 下的说明文件。

这条只做“有没有一起改”的结构检查，**内容是否真同步要人看**。最低要求：

- README 的运行方式与测试命令必须能照抄执行；
- 契约里的 `spec.acceptance` 与 README 写的能力一致，不出现“README 说能存档、契约里没有存档验收”这种错位。

## 发布副本

交付物放在桌面或制品目录时，必须与仓库内文件同字节。校验方式：

```powershell
(Get-FileHash .\index.html -Algorithm SHA256).Hash -eq (Get-FileHash "$env:USERPROFILE\Desktop\星跳冒险.html" -Algorithm SHA256).Hash
```

不改文件只改路径时也要重算哈希并回填契约 `verification.evidence`，否则证据指向的是旧字节。
