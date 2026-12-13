# 上传 GitHub 前清单

这份清单只列**会卡住发布**的事，不写“记得写 commit message”这种废话。

## 1. 许可证（必须先定，不能留白）

没有 `LICENSE` 的仓库在法律上是“保留所有权利”，别人不能复用，GitHub 也不会显示协议。三个常用选项：

| 许可证 | 适合 | 代价 |
|---|---|---|
| `MIT` | 想让别人随便用、随便改 | 别人可以闭源商用，你不担责 |
| `Apache-2.0` | 同上，但要求标注专利授权 | 文件更长，需带 `NOTICE` |
| 暂不授权（私有仓库） | 还在打磨 | 别人看不到也用不了 |

选好后把全文放进根目录 `LICENSE`，并在 README 末尾加一行 `License: MIT`。

## 2. 仓库形态

建议**拆两个仓库**，别混：

- `aipc`：标准、校验器、示例契约。面向“给 AI 写代码定规矩”的读者。
- `star-hop`：那个游戏。面向“想直接玩”的读者。

混在一起的问题：想玩的人要 clone 一堆 Python 规范，想用标准的人会以为游戏是标准的一部分。真要放一起，就把游戏挪到 `examples/star-hop/` 并只保留契约与测试，桌面可玩的 HTML 发 Releases。

## 3. 隐私与路径（已处理）

- `aipc-v0.3` 内无 `C:\Users\...` 绝对路径；
- `star-hop/aipc.json` 原本写了本机绝对路径，已改成 `%USERPROFILE%`，提交前再 `grep -r "C:\\\\Users"` 复核一次；
- 提交身份用仓库级配置，别把个人邮箱写进 `git config --global`：

```bash
git config user.name "你的名字"
git config user.email "you@example.com"
```

## 4. 推之前跑一遍

```bash
cd aipc-v0.3
python aipc/validate.py --demo            # 期望：2 正例 / 9 反例 / 1 演示 / strict 全通过
python aipc/git_context.py --self-test    # 期望 16/16
python aipc/test_map.py --self-test       # 期望 5/5
grep -rn "C:\\\\Users" --include=*.json --include=*.md .
```

## 5. GitHub 侧建议

- 开 **branch protection**：`main` 必须过 `aipc` workflow 才能合；
- workflow 里 `--demo` 是自检，`aipc.json` 的 `--evidence-root .` 才是对真实契约的检查，两者都留；
- 仓库描述里不要写 “Mario / 超级马里奥” 之类的商标词，写“横版跳跃玩法”即可；
- 想要别人一键试：给 `star-hop` 开 GitHub Pages，把 `index.html` 作为首页。

## 6. 已知不能承诺的事

- 真实 git 端到端（`git_context.py` 在真仓库、真 diff 上跑）**没验过**，本机无 git；
- GitHub Actions 的 workflow **没实跑过**，只做了语法检查；
- 上传后如果 CI 报 `GIT-001`，多半是 `fetch-depth` 没设 0，workflow 里已经写了，别删。
