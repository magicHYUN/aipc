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

## 6. 没有 git 的机器怎么发（REST API 路线）

本机没有 `git`、没有 `gh`、装不了 `winget` 时，整个发布可以只用 GitHub REST API 完成：建仓库 → 建 blob → 建 tree → 建 commit → 移动 `main` → 建 Release → 传附件。这条路实测跑通过（52 文件、20458 字节附件），但有两个坑，报错信息都不会指向真实原因：

- **空仓库不能直接建 blob。** 对刚建好的空仓库 `POST /repos/{o}/{r}/git/blobs` 返回 `409 Git Repository is empty`。必须先用 Contents API `PUT /repos/{o}/{r}/contents/README.md` 造出第一个提交，之后 blob/tree/commit 才能用，最后 `PATCH /repos/{o}/{r}/git/refs/heads/main` 指到完整提交。
- **仓库含 `.github/workflows/` 时必须给 Workflows 权限。** 细粒度 token 只有 Contents 写权限时，`POST /git/trees` 会返回 `403 Resource not accessible by personal access token`，看起来像权限配错了仓库或没生效，实际是缺 `Workflows: Read and write`。判定方法：同样的请求只放 5 个不含 workflow 的文件能成功、放到第 10 个（正好轮到大 workflow 文件）就 403。

token 最小集（细粒度、All repositories）：`Administration: RW`（建仓库）、`Contents: RW`（blob/tree/commit/release）、`Workflows: RW`（只要仓库里有 workflow 文件就必须给）。用完立刻在 Settings → Developer settings 里删掉，别留着过期。

## 7. 已知不能承诺的事

- 真实 git 端到端（`git_context.py` 在真仓库、真 diff 上跑）**没验过**，本机无 git；
- GitHub Actions 的 workflow **没实跑过**，只做了语法检查；
- 上传后如果 CI 报 `GIT-001`，多半是 `fetch-depth` 没设 0，workflow 里已经写了，别删。
