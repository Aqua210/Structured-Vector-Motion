# R3-001 · PR #4 合并后技术复核

日期为 2026-12-01。本次由独立审查协作者只读复核准确提交的源码和测试，另行核对 GitHub 的运行与讨论记录。记录范围为 PR #4 的 S11D 和 Armor 加固。PR #3 只核对合并与 CI 状态。

## 复核基线

| 对象 | 提交与证据 |
| --- | --- |
| 上游 PR #3 · Studio 与 Phase 1 | 合并提交 `1e5f4e0857a604b4107c80dfedaff559cbe201ba`。[合并后 CI #199](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/46429877426) |
| 上游 PR #4 · S11D 与 Armor | PR head `c18c260712ded88f04692fd6a6cfeafc33696d66`，合并提交 `a5ee60e70d05a49c7433114eb0d33986cbac6280`。[PR #4](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/4) · [合并后 CI #201](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/46432269592) |

PR #3 与 #4 在合并提交上均通过 Windows / Ubuntu × Python 3.11 / 3.12 的四项 CI。截至本次复核，两个 PR 均无已提交的 GitHub Review 或审查讨论记录。本文件记录事后技术复核，正式签收由项目审查与策划流程另行记录。

## 实现与测试覆盖

- **S11D 视频摄取。** CLI 限制读入字节数，超限时在解码前拒绝。输出在同一文件系统内暂存，核对工件摘要后一次性发布到新的目录。回归覆盖超限、写入中断、临时文件清理及已有输出保留。[实现](../../svm/cli.py) · [回归测试](../../tests/test_video_ingestion_hardening.py)
- **Armor 验证。** 解码读取初始有界快照，报告和文档引用同一源摘要。发布前复核原路径内容，仍被替换时拒绝。主 CI 中的 9 项 Armor 测试使用可公开复现的合成片段，覆盖成功输出、追踪拒绝和失败清理。真实标注视频的端到端结果属于本地验证范围。[实现](../../research/studio-motion-reconstruction/armor_validation.py) · [主 CI 作业](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/46432269592/job/141894851397)
- **技术结论。** 复核通过 S11D 与合成 Armor 的生产代码检查。五线验收仍需跟踪下列补项。常规 CI 覆盖声明仅适用于已运行的 Windows 与 Ubuntu 矩阵。下一阶段的 Studio 浏览器交互验收由策划 PR #7 单独列项。

## 补项与提交路径

| 补项 | 证据与处置 |
| --- | --- |
| Armor 测试清理 | 合并版本会递归清理固定共享目录，可能删除其他测试的数据。已有 PR 将清理范围收窄到本次创建的唯一目录，待单独审查和合并。[PR #5](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/5) |
| Armor 研究测试进入 CI | 合并版本的 `unittest discover -s tests -v` 未执行研究目录中的 7 项测试，其中 5 项由 PR #4 添加。补充显式 CI 步骤，覆盖快照清理、PNG 编码失败、并发创建的目标目录和部分写入失败。[研究测试](../../research/studio-motion-reconstruction/test_armor_validation.py) · [CI 配置](../../.github/workflows/ci.yml) |
| 文档提交路径 | `5d60da2` 直接进入上游 `main`，其后继是 PR #3 的合并提交。历史保留。上游状态更正已走独立 PR，审查和合并结果应以该 PR 记录为准。[提交历史](https://github.com/Gay-wushuang/Structured-Vector-Motion/commit/5d60da22082423d56788126d2d147655aa69d753) · [更正 PR #6](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/6) |
| 策划基线 | `e0baeff` 是基于 `1063d9c` 的原始快照。后续提案已基于 `a5ee60e` 更新合并和 CI 状态，并将下一步收窄为 Group Transform Track 的创建和初始关键帧。[策划 PR #7](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/7) |
