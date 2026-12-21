# SVM R9 · Studio Fill 离散颜色动画

## 基线与范围

上游 main 与派工基线均为 `2fc3ff34720ffdf53eb609a0cc57f95836dca348`。R8 发布 CI #316
四格作业均实际检出该 SHA，每格 611 项 unittest 和 7 项 Armor 通过。R8 Halo
时间轴补充记录 `ce8878ebef4871920237afe4a0f1f3ae864e3d8b` 和独立审查
`c8d4910d32902edc6b7a1df5328cfe12434bd18c` 已核对。
[R8 发布 CI](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/49772461833) · [R8 时间轴补充](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/ce8878ebef4871920237afe4a0f1f3ae864e3d8b/docs/planning/style-opacity-r8.md) · [R8 独立审查](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/c8d4910d32902edc6b7a1df5328cfe12434bd18c/docs/reviews/r8-style-opacity-88443f9.md)

Motion 动画编辑为第一优先级。普通 Studio 中为已有 presentation.styles 记录的 Entity
创作 fill Track。建轨和 tick 0 首键共用一笔 Transaction，使用已登记的
CreateStyleTrackChange 和 AddKeyframeChange。补键、改值分别用 AddKeyframeChange、
SetKeyframeValueChange。接受产生单个子 Revision。颜色接受精确字符串 `none`、
六位 HEX 与八位 HEX，沿用 Core 的大小写保留及 hold 离散取样。
[Spec 33](../../spec/33-style-opacity-motion.md) · [R8 契约](../technical/style-opacity-authoring-r8.md) · [Studio 路线](motion-studio-next-slice.md)

Demo 002 的 entity:a-face 基础 fill 是 `#FFF0D6`，用于建轨。track:a-body-fill
已有 tick 0、48、96、144、168，用于在 tick 24 等空位补键、已有键改值及分段保持。
既有填色、stroke、opacity、构造和几何身份由文档差异和 FINAL 取样验证。
[Demo 002](../../demo/002-style-rhythm/scene.svm.json)

## 五线交接

| 线 | 分支 | 交付 |
| --- | --- | --- |
| ① 策划 | `agent/planning-r9-style-fill`、`codex/r9-style-fill-integration` | 签收、整合、发布及台账。 |
| ② 文档 | `agent/docs-r9-style-fill-contract` | 统一命令、状态、权限与验收契约。 |
| ③ 实践 | `codex/r9-style-fill` | Studio Session、HTTP、Inspector 及时间轴交互。 |
| ④ CI | `codex/r9-style-fill-tests` | 夹具、独立 HTTP、Edge、四格日志。 |
| ⑤ 审查 | `agent/review-r9-style-fill` | 只读预审和同候选独立报告。 |

以 R8 共享 Session、普通 Proposal、会话锁、独立候选 Runtime 及先准备后发布的流程为依赖。
以签收契约明确统一请求、服务端生成的稳定 ID、新候选令牌、确认/取消及旧入口兼容。
正常 Schema 的 set_keyframe_value deny、Core-only add_keyframe deny、create_style_track
的已登记 intent 和注入拒绝证据沿用 R8 的实际验证范围。
[Change Authority](../../svm/change_authority.py) · [Policy](../../svm/policies.py)

## F1–F6 验收

| 编号 | 要求 |
| --- | --- |
| F1 | a-face 建轨与 tick 0 首键原子提交，默认基础 fill，颜色合法，支持 hold、既有 timebase 与静态默认 24，Core 版本升级规则。重复轨与缺 Style 原子拒绝。 |
| F2 | a-body-fill 在非零空位补键及已有键改值，含 tick 0。验证 none、6/8 位 HEX、大小写、关键帧前后边界及末键保持。确认播放头可移到其它 tick。轨道及既有键身份、其它 Style 与构造保持。 |
| F3 | 400/403/409、同值改值、重复 tick、旧令牌、字段、三层权限与复核。 |
| F4 | 取消、替换、过期、并发接受、Undo/Redo、重开及渲染或响应失败后的原态与重试。 |
| F5 | 真实 Edge 时间轴和 Inspector 操作，带 Style 的路径图层也可到达。预览期已接受工程下载和 FINAL 导出、接受后保存重开及固定 viewBox 的颜色/字节取样。 |
| F6 | R8 opacity、Group、Phase 1、独立片段、旧数值入口与 Golden 回归。 |

签收完整契约 SHA 后发给实践与 CI。整合提交就绪后，同一完整 SHA 交 CI 与审查。
四格 Actions、真实 Edge 和独立审查均通过后刷新上游 main 并比较差异，干净本地
main 汇入候选后复验。上游变动时先同步并重验。发布经正常非强制推送，核对远端
SHA、main CI 与工作区状态。

## 并行事项

A 线 #16/#17/#19/#20/#21 按自身门禁管理。B 线 #22 为 R3 重现再绑定，单独验收。
#14 治理讨论以入库的 #18 说明为现行依据。A、B、C 各自验收，C R1-002 继续 DRAFT，
G1 与 Phase 1 D1 分开。Camera、移动或删除关键帧、连续颜色插值在后续切片。
[#22](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/22) · [#21](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/21) · [C 派工](video-repair-v0-dispatch.md)

## SHA 台账

| 项目 | 证据 |
| --- | --- |
| 冻结契约 | `ce1961cf054a0efd2ad43eae04de6a27230ad89d` §1–7 |
| 实践 | `1cc886cfe303f3f653d39e3894526b30bfa0f241` |
| 独立测试 | 夹具 `aef543ef483437e9b11ecd25ca6e8ee2d510e48d` · 测试 `6ed77fd3a99197dd3dc187aeb196857afd0da8d8` |
| 集成候选 | `bb00463c43d80f4a11089371bdb21afdcb237a97` · [四格 CI #325](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50510671859) |
| 独立审查 | `1ae63397954e6c9fb0b7db25a626920796512cef` · [PASS 报告](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/1ae63397954e6c9fb0b7db25a626920796512cef/docs/reviews/r9-style-fill-bb00463.md) |
| 上游 main | `c7b765dab74e312d2ca271a5f540283bd409b6fc` · [发布四格 CI](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50619497262) · PASS |

## 契约签收

策划正式签收文档线 `ce1961cf054a0efd2ad43eae04de6a27230ad89d` 的 §1–7，
统一动作 `preview-edit-fill`、operation=create/add/edit、候选 kind=style-fill，
hold、新令牌及三层权限边界。原文 DRAFT 记录起草状态，以此完整 SHA 的策划签收为准。
[冻结契约](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/ce1961cf054a0efd2ad43eae04de6a27230ad89d/docs/technical/style-fill-authoring-r9.md)

预审确认 Core 会保留合法 HEX 的字母大小写和 alpha，完全相同的字符串才是同值改值。
Inspector 应支持三种颜色格式的完整往返。

实践提交的策划复测完成 Demo 002 建轨、补键与改值，并验证 tick 23/24/47/48、
95/96 和末键后的 hold 取样及固定视口重开。实践线的 Edge 另使用带 Style 的
CreatePath 工作副本，完成 22 个界面操作，九份固定取景 FINAL 样本重开前后
逐字节一致。正式验收以整合候选为准。

## 候选签收与发布复验

候选 `bb00463c43d80f4a11089371bdb21afdcb237a97` 的 F1–F6 正式通过。独立 CI 与策划
分别核对四格 push CI 的实际 checkout，每格 626 项 unittest、7 项 Armor 通过。
独立 HTTP 15 项、Golden O 9 项、14 项 CLI 冒烟及静态检查通过。真实 Edge 完成
22 项操作、九份固定取景 FINAL SVG 保存重开逐字节一致，原始 Demo 002 未变。
独立审查报告 `1ae63397954e6c9fb0b7db25a626920796512cef` 绑定同一候选，阻断清单为空。
附加 Edge 验证实际几何节点 none、八位颜色 alpha、大小写往返及 R8 opacity 回归。

策划确认远端 main 仍为固定派工基线；将在干净本地 main 快进至签收候选并汇入
此策划签收文档，再执行本地全量、静态、CLI 与 Edge 复验。正式推送及发布 CI
证据登记在策划分支的最终台账。

## 上游发布复核

发布前再次核对上游 main 为 `2fc3ff34720ffdf53eb609a0cc57f95836dca348`，干净本地
main 快进至签收候选，再合入策划签收 `71deff7ab1dd87cdc4cd21cee7709100238e297c`。
最终发布提交为 `c7b765dab74e312d2ca271a5f540283bd409b6fc`，与候选的唯一内容
差异为本策划文档。Core、Schema、Spec、Demo 与 CI 配置均保持固定基线内容。

本地 Windows Python 3.12.9 的发布 checkout 执行 19 项 CI 工作流检查，全部退出 0，
包括 626 项 unittest、7 项 Armor、Ruff 格式与检查、Pyright 及 CLI/Golden 冒烟。
同一发布 checkout 的真实 Edge 再完成 22 项操作、九份固定取景 FINAL SVG 重开
逐字节一致，浏览器错误为零。最终检查通过后正常非强制直推 main，远端 SHA
和干净本地 main 如上所记。未创建 PR。

发布 [Actions](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50619497262)
四格均 SUCCESS，逐格实际 checkout 由原始日志 `git log -1 --format=%H` 核对为发布 SHA。

| 平台 | Python | 测试 | 作业 |
| --- | --- | --- | --- |
| Ubuntu | 3.11 | 626 + 7 全过 | [156193670896](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50619497262/job/156193670896) |
| Ubuntu | 3.12 | 626 + 7 全过 | [156193671006](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50619497262/job/156193671006) |
| Windows | 3.11 | 626 + 7 全过 | [156193670656](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50619497262/job/156193670656) |
| Windows | 3.12 | 626 + 7 全过 | [156193670985](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50619497262/job/156193670985) |

R9 状态为 RELEASED，F1–F6 关闭。集成候选与独立审查证据保留原 SHA 和分支。
本轮发布后记录保留在策划分支。Camera 后续单独派工，A/B/C 独立验收，C R1-002
继续 DRAFT，G1 与 Phase 1 D1 分开管理。

## 发布后独立审查补验

审查线追加报告 `2187caf4706b93d1c1af07df31226427e6890f8d`，仍绑定签收候选
`bb00463c43d80f4a11089371bdb21afdcb237a97`。正常 HTTP 的 R8/R9 双向候选替换、
五个不同令牌、旧确认及取消 409、无令牌请求 400、故障后原令牌重试及并发单次提交均通过。
审查线另核对正式发布 SHA 与四格作业实际 checkout 一致，各 626 项 unittest 加 7 项 Armor。
本追加证据归档于策划分支，原签收候选和已发布 main SHA 保留。
[追加独立审查](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/2187caf4706b93d1c1af07df31226427e6890f8d/docs/reviews/r9-style-fill-bb00463.md)
