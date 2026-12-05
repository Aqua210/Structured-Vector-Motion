# SVM-CI-011-F · A 域最终 CI 验收报告

日期：2026-12-05
仓库：`https://github.com/Aqua210/Structured-Vector-Motion`
状态：**BLOCKED / NOT_RUN**（未开始最终签收测试）

## 1. 候选 SHA 与分支

| 项目 | SHA / 分支 | 状态 |
| --- | --- | --- |
| A-013.1 候选 | `fdac46f100ca3bff4b90aca42740ff312c4deeab` | 本地 `codex/a0131-review-fix`，未推送 |
| A-014 候选 | `7d9de1cb8bf71e00e7031fa910dee16659c5ca02` | 本地 `codex/a014-geometry-acceptance`，未推送；包含 A-013.1 候选 |
| 当前主工作区分支 | `codex/a0131-review-fix` @ `fdac46f` | 代码干净 |
| A-014 工作区 | `C:\Users\85290\Desktop\创新创业项目\SVM-A014-acceptance` @ `7d9de1c` | 代码干净 |
| 远端唯一相关分支 | `origin/codex/a-013.1-a-014` = `cbf74d2` | 不是最终候选 |

四个平台应使用同一候选 `7d9de1c`（含 `fdac46f`）。当前无法确认，因为该 SHA 未推送，GitHub Actions 没有对应运行。

## 2. 独立审查报告

| 候选 | 审查报告 | 结论 |
| --- | --- | --- |
| A-013.1 | `C:\Users\85290\Desktop\创新创业项目\REVIEW-003-70a401f\REVIEW-003.md` | `CHANGES_REQUIRED`（基线 `70a401f`）；`fdac46f` 是整改提交，独立复审尚未完成 |
| A-014 | 未找到 | 无独立审查报告；A-014 文档 §9 明确“交给独立审查线”，§7 记录 A-013.1 复审仍待确认 |

补充：`docs/reviews/ci-011-f-review.md`（未跟踪）审查的是候选 `70a401f` 的 CI-011 历史运行，**不是** `fdac46f`/`7d9de1c` 的独立审查，不能替代。

A-013.1 文档 §11 明确：“提交到 `codex/a0131-review-fix` 后停止，等待独立复审线复核；不宣布正式验收通过，未合并。”
A-014 文档 §9 明确：“交给 CI 测试线与独立审查线。不宣布正式验收通过；不提交、不合并。A-013.1 的独立复审结论仍待审查线确认。”

因此两项候选均未完成独立审查前提，按任务要求不得开始最终签收测试。

## 3. GitHub Actions Run

- 候选 `fdac46f` / `7d9de1c`：**无 Run URL**。分支未推送，远端不存在对应 ref。
- `origin/codex/a-013.1-a-014` 仅有 `cbf74d2`，不是最终候选。
- 历史参考（**不合格**）：`70a401f` 的 [run 47267967336](https://github.com/Aqua210/Structured-Vector-Motion/actions/runs/47267967336)，四组 job 成功；按任务第 7 条，不能代替新候选 SHA 的结果。
- GitHub Actions API 查询返回 HTTP 403（未认证/被限流），未能进一步枚举运行。

## 4. 四平台结果

| 平台 | 候选 SHA | 结果 | 通过/跳过/失败 | 耗时 |
| --- | --- | --- | --- | --- |
| Ubuntu + Python 3.11 | `7d9de1c`（计划） | **NOT_RUN** | N/A | N/A |
| Ubuntu + Python 3.12 | `7d9de1c`（计划） | **NOT_RUN** | N/A | N/A |
| Windows + Python 3.11 | `7d9de1c`（计划） | **NOT_RUN** | N/A | N/A |
| Windows + Python 3.12 | `7d9de1c`（计划） | **NOT_RUN** | N/A | N/A |

未执行原因：候选未推送，无法触发 GitHub Actions；独立审查未完成，最终签收测试不得开始。未将 skipped 记为 passed，也未伪造通过记录。

## 5. 测试项状态

按 `.github/workflows/ci.yml` 的全部要求：

| 测试项 | 状态 | 说明 |
| --- | --- | --- |
| Ruff format | **NOT_RUN** | 无候选 CI 运行 |
| Ruff lint | **NOT_RUN** | 无候选 CI 运行 |
| Pyright | **NOT_RUN** | 无候选 CI 运行 |
| 全项目 unittest | **NOT_RUN** | 无候选 CI 运行 |
| A 域 mask_geometry 全部测试 | **NOT_RUN** | 无候选 CI 运行 |
| 既有 Armor 测试 | **NOT_RUN** | 无候选 CI 运行 |
| CLI 测试 | **NOT_RUN** | 无候选 CI 运行 |
| Golden 测试 | **NOT_RUN** | 无候选 CI 运行 |
| OpenCV 测试 | **NOT_RUN** | 无候选 CI 运行 |
| 结构关系测试 | **NOT_RUN** | 无候选 CI 运行 |

## 6. 环境依赖

- 当前 Windows 本地：无 `ffmpeg`、无 `ffprobe`；`av`（PyAV）未安装；`imageio_ffmpeg` 未安装。
- 历史 `70a401f` CI：四组主测试均为 `Ran 573 tests`、`OK (skipped=1)`；唯一 skip 是 C7 `test_exported_video_fully_decodes`，原因是 `FFmpeg/PyAV media tools unavailable`。该 skip 不计为通过，且仅属于历史候选。
- 新候选的四平台环境依赖未执行、未验证。

## 7. 失败日志

- 候选 `fdac46f` / `7d9de1c`：无失败日志（未运行）。
- 历史 `70a401f`：run `47267967336` 四组成功，无失败 job；1 个媒体解码 skip。

## 8. 最终结论

**未通过 / NOT_RUN / BLOCKED。**

原因不是测试失败，而是最终签收前提未满足：

1. A-013.1 的 `REVIEW-003` 结论为 `CHANGES_REQUIRED`；`fdac46f` 整改后尚无独立复审报告。
2. A-014 没有独立审查报告。
3. `fdac46f` / `7d9de1c` 均未推送，无 GitHub Actions run，四平台无法执行。
4. 历史 `70a401f` 运行按任务规则不能替代新候选。
5. FFmpeg/PyAV 在现有环境缺失，媒体解码只能记为 skip，不能记为通过。

## 9. 解除阻塞所需

1. 对 `fdac46f` 完成 A-013.1 独立复审并出具报告。
2. 对 `7d9de1c` 完成 A-014 独立审查并出具报告。
3. 将同一候选 `7d9de1c` 推送到远端分支，触发 GitHub Actions。
4. 在四平台用同一 SHA 执行全部测试，保留完整日志与 Run URL。
5. 更新 A-014 文档：文档开头仍写“尚未提交、不是密封候选”，与已提交的 `7d9de1c` 不一致。
6. 记录/补齐 FFmpeg/PyAV 环境；未执行媒体解码必须保持 skip，不得签为通过。

本报告未修改实现代码、未推送、未合并、未运行候选测试。
