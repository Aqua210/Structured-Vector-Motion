# SVM R4-001 · Group Motion Authoring R1 研发调度

## 1. 决议与执行基线

**Motion 动画编辑为最高优先级。第一阶段只开放 Group Transform 的四个通道，先让用户从 Studio 为一个尚无轨道的通道创建 Track，并原子记录 tick 0 的首个 Keyframe。** 四个通道共用一份命令合同、预览与接受路径、修订历史和测试模板。本提交只交付调度文档。实施、PR 审查及合并另走各自流程。

| 对象 | 2026-12-01 核对结果 |
| --- | --- |
| 固定 main | `a5ee60e70d05a49c7433114eb0d33986cbac6280`，上游 main 与指定基线一致。Windows / Ubuntu × Python 3.11 / 3.12 的四项检查成功。 [main CI #201](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/46432269592) |
| Studio 基线 | PR #3 已合并为 `1e5f4e0`，PR #4 加固已合并为固定 main。 [PR #3](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/3) · [PR #4](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/4) |
| 独立待审项 | #5 只改 Armor 测试暂存目录清理，#6 刷新 C 线状态，#7 刷新 R3 总计划。三条仍开放，固定 HEAD `3956092`、`6811d43`、`e96b888` 的 PR CI 已成功。各自审查与合并状态由原 PR 跟踪，R4 可从固定 main 开工。 [PR #5](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/5) · [CI #204](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/46583826004) · [PR #6](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/6) · [CI #207](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/46584006153) · [PR #7](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/7) · [CI #210](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/46584024959) |
| 其他开放项 | #8 补录 PR #4 复核和 Armor CI，#9 是多间隔稀疏观测规范草案。两项各自维护，无 R4 实施前置。 [PR #8](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/8) · [PR #9](https://github.com/Gay-wushuang/Structured-Vector-Motion/pull/9) |

固定 main 尚未收录 `docs/planning/motion-studio-next-slice.md`。本计划已对照原 R3 提交 `e0baeff` 及 PR #7 的固定更新稿，并从固定 main 重新核对代码。边界依据 [AGENTS.md](../../AGENTS.md)、[R3 总计划（PR #7 固定稿）](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/e96b888e8423ebb9bb086bf7fe1337a556268e3c/docs/planning/motion-studio-next-slice.md)、[Spec 31](../../spec/31-group-transform-motion.md) 和 [Spec 32](../../spec/32-easing-interpolation.md)。

## 2. 已有 Core 能力与 Studio 缺口

| 能力 | Core 已有合同 | 编辑器缺口 |
| --- | --- | --- |
| 创建轨道 | `CreateGroupTransformTrackChange` 查找已有静态 transform 的 Group，检查目标唯一、正整数 timebase 和合法插值。Change Authority 记录 `create_group_transform_track`、Group ID 和精确属性。 | Studio 能列出已有 Group 和轨道。Group Inspector 只遍历已有轨道，无可用通道清单或创建入口。`_parameter()` 的自动建轨针对 Operation 参数。 |
| 首帧与后续帧 | `AddKeyframeChange` 准备稳定 ID、唯一整数 tick 和规范化数值。两个 Change 进入同一 Transaction，整份候选通过验证才允许接受。已有轨道的值编辑走 `SetKeyframeValueChange`。 | Studio 可在已有 Group 数值 Keyframe 上改值，缺在新 tick 补 Group Keyframe 的入口。`DocumentEditorSession.create_track()` 已有创建加首帧的范式，入口目前只接受 Operation。 |
| 预览与接受 | `ProposalAcceptor.validate()` 可执行普通候选的完整权限与文档验证，`accept()` 校验当前 base 后提交。 | Studio 已有 scope 预览和前后对照，范围限已有 Group 位移 Keyframe，且同轨需要其他 Keyframe 作保护锚点。建轨走普通 Proposal。Golden O 和既有位移锚定入口继续使用 anchored 权限。 |
| 求值和版本 | Group 线性目标最低为 Motion v0.3，`ease-in-out` 用既有 v0.4 smoothstep，Core 按现行规则保留兼容的更高版本。取样在临时快照上应用 Group transform。 | Studio 已能播放导入的相关轨道。建轨时通过同一个已支持的插值字段选择 `linear` 或 `ease-in-out`，默认 `linear`。曲线和版本由 Core 管理。 |
| 修订与历史 | Revision ID 按规范化 Document 哈希、父节点、Transaction ID 和消息派生。Store 可 checkout 已有节点。 | Studio 有会话内 Undo/Redo，旧 Editor 有父节点 checkout 和 Golden O 真实分支。首期迁移既有历史行为，完整历史面板排在后续。 |

参考 [Core Change 与 RevisionStore](../../svm/revisions.py)、[Change Authority](../../svm/change_authority.py)、[ProposalAcceptor](../../svm/proposals.py)、[DocumentEditorSession](../../svm/editor_motion.py)、[Studio 后端](../../svm/studio.py)、[Studio Timeline / Inspector](../../editor/studio/studio.js)。

## 3. 唯一实施架构与边界

```text
Studio Inspector / 旧 Timeline 兼容入口
       -> 现有 HTTP Handler 的请求校验和会话锁
       -> DocumentEditorSession
          -> ProposalAcceptor -> RevisionStore
          -> MotionEvaluator / Evaluator -> SVGRenderer
```

- **编辑会话归 `DocumentEditorSession`。** 从现有实现提取共用的命令、预览、接受和历史导航。每个已打开工程由一个 Session 持有一份当前 Store、Artifact resolver、已接受 Runtime、待接受候选与 Redo 路径。Studio 通过组合使用该实现。严禁创建第二套 Session，或让 Studio 与共用 Session 双写 Store、pending 或 Redo。旧 `svm.editor_server` 作为薄兼容入口，保留 Operation 轨道及 Golden O 行为。
- **Studio 保留装配职责。** 项目打开、取景、SVG 导入、Phase 1 对照与引导重建仍从 Studio 进入。将其现有变换几何取景和可选后端能力接到共用会话；旧 Session 的矩形/椭圆子集只约束旧入口，Studio 必须能打开 Demo 001。参考视频仍使用既有只读来源约束和受控对照编辑范围，禁止把新建轨命令开放到对照模式。
- **Core 合同冻结。** 复用原有 `ProposalAcceptor`、`RevisionStore`、`MotionEvaluator` 及注册 Change。严禁改变 Core Motion 语义、Registry、文档格式、内容哈希规则或插值。Studio 前端只投影服务器给出的可创建通道、采样值和候选画面。建轨属于结构变更，候选与已接受 Runtime 隔离，接受后使用新结构的 Runtime。既有稳定结构改值沿用相应的缓存 transition 规则。
- **沿用已有运输与信任边界。** 使用 Studio 的 `POST /api/action`、Host/Origin/JSON/请求头校验及会话锁。旧路由委托同一 Session 实现。保存与导出从已接受快照取数据，导出使用当前 FINAL。既有 SVG/CSP 防护、媒体来源、错误回滚及版本兼容一并回归。

## 4. 首期命令及原子提交

| 合同项 | 第一阶段约定 |
| --- | --- |
| 建轨入口 | Group Inspector 显示尚未入轨的通道、基值及可选插值。默认填入已接受 `Group.transform` 的对应分量，允许显式输入首帧数值。提交预览 action `preview-create-group-track`。 |
| 请求 | 沿用 `revision`、`tick`。追加 `group_id`、`property`、`value` 与可选 `interpolation`。`tick` 仅为画布取样位置，首帧固定为 tick 0。服务端采用已有 timebase，静态工程沿用 Studio 的 24 ticks/s 默认。 |
| 验证与准备 | 以当前 base 读取 Group、transform 和已占用目标，生成 Track/Keyframe ID。用 `CreateGroupTransformTrackChange` 和 `AddKeyframeChange(..., 0, value)` 组成**同一个 Transaction、同一个 Proposal**。验证权限（包括建轨和加关键帧各自的 Change Authority）并用隔离候选求值渲染。 |
| 预览 | 返回候选图、目标及已接受 Revision。可以看前后、切换取样 tick 和取消。候选记录与已接受 Document、图、Undo/Redo 和正式导出隔离。首帧沿用基值时，前后 SVG 允许相同。 |
| 接受 | 沿用 `accept-preview` 和 `clear-preview`。接受只提交服务端暂存的原 Proposal，请求携带当前 `revision` 和当前 `preview` 标识。首次有效接受写入一个子 Revision。两个 Change 共进共退，验证、权限或预渲染失败时 head 和图未改变。 |

四个通道的唯一差异是 Core 已定义的取值位置与约束。平移 x/y 使用各自独立 Track，先接通 x 后覆盖 y。旋转保留记录角度及符号，沿用 Core 插值，初始值和之后的数值都采用有限数字。Scale 为正的统一比例。四者都通过同一个命令，以 `property` 选择目标。Group origin、成员、构造、渲染顺序与绑定保留。

## 5. Revision 身份、并发和历史

1. **一次候选只能接受一次。** 候选在 Session 内绑定 base、Proposal 和本次预览标识。预览标识可区分重建、取消或替换后的同内容候选，独立于 Core Revision ID。服务端在同一会话锁内检查请求 base、仍有效的 pending 及其标识，再交 `ProposalAcceptor.accept()`。旧 head、过期/已消费候选和并发重复接受返回冲突语义（HTTP 409），刷新后可重试。拒绝旧请求时保留已接受状态和其他有效候选。
2. **身份以 Store 为准。** 新轨与首帧 ID 在预览时产生，接受沿用原 ID，保留 Group、Entity、Operation 和已有 Track/Keyframe 的标识。HTTP 响应返回完整 Revision ID。撤销与重做只 checkout 真实快照，导航和重开会失效旧候选，即使再次到达相同 Revision ID。Golden O 的已授权 sibling 接受继续依其合同处理。
3. **Undo/Redo 复用 Studio 手势。** Undo 后 Track 与首帧一起消失，Redo 恢复同一子 Revision 及 SVG。在旧节点接受新的编辑时，普通 Redo 路径清除，历史 DAG 中的旧子节点仍可追溯。相同 base、相同记录内容与事务身份可得到同一 Revision。保存工程只持久化已接受 Document，重开以该快照建立会话根。

## 6. 文件责任和实施顺序

| 责任线 | 下一阶段所有权 | 交接 |
| --- | --- | --- |
| 策划 | 本计划、范围门禁、候选 SHA 和升级决策 | 签收四通道建轨覆盖和后续任务边界 |
| 实践 | [共享会话](../../svm/editor_motion.py)、[Studio 装配](../../svm/studio.py)、[旧 HTTP 兼容](../../svm/editor_server.py)、[Studio UI](../../editor/studio/studio.js)。布局有需要时才调整 `editor/studio/` 既有资源。 | 可运行候选、对应的最小实现及可复现操作 |
| CI 测试 | [Studio 测试](../../tests/test_studio.py)、[Editor 测试](../../tests/test_editor_motion.py)、[HTTP 测试](../../tests/test_editor_server.py)。基线夹具用 [Demo 001](../../demo/001-group-motion/README.md) 与 [Spec 31 示例](../../examples/023-group-transform-motion.svm.json)。 | 固定候选 SHA 的独立测试、矩阵日志、一次浏览器操作记录 |
| 文档 | 命令合同、用户步骤与 demo 工作副本操作。以 [Spec 31](../../spec/31-group-transform-motion.md) 和 [Spec 32](../../spec/32-easing-interpolation.md) 为规范。 | 与实现 SHA 对应的使用说明和录入示例 |
| 审查 | 复查唯一 Session、两 Change 原子接受、权限、回滚、并发与 Core 非回归 | 带复现依据的签收或阻塞项 |

实施次序按依赖冻结。

1. **共享会话接线。** 先迁移 Studio 的 Store、普通 Projection、History 和普通/锚定候选到唯一实现，验证旧入口、对照工程和 Studio 打开 Demo 001。接口先覆盖四个目标枚举。
2. **`translate.x` 端到端。** 打开 Demo 001 的工作副本，选 Signal Group（`group:` 后是 64 个 `3`），其 `translate.x` 尚无轨道，源 timebase 为 24。用同一界面完成预览、取消、接受和 Undo/Redo。
3. **`translate.y`、旋转、scale 接续。** 使用同一路径加入通道参数化覆盖。Demo 001 的 Signal Group 已有这三条轨道。独立用 Spec 31 示例的内存副本，每次移去待建目标的既有轨道来验证新增，保留源文件。依次验证 y 的独立性、带符号旋转与正 scale 拒绝分支。四通道均达标才签收首期。
4. **独立验收。** 实践提交实现 SHA，CI 在同一 SHA 跑全量矩阵和产品操作，审查复核权限边界与并发。Core、规格和 Demo 的差异范围由审查再次确认。

## 7. 第一阶段验收标准

| 方面 | 可判定标准 |
| --- | --- |
| 产品入口 | 用户从正常 Studio 打开 Demo 001，选择 Signal Group 看到 `translate.x` 可建。以例如 `0.25` 的首帧值预览变换。另三种通道通过同一 API 和 UI 路径。已占用目标不可重复创建。 |
| 候选与接受 | 预览及取消保持 head、Document 和 Revision 数目一致。接受后父 ID 等于请求 base，首次得到一个子 Revision，其中恰有新增的一个 Track 和一个 tick 0 Keyframe。保存或导出待接受画面时仍得到已接受快照。 |
| 合同反例 | 未知 Group、没有 transform、未知通道及 origin、重复目标、非有限值、scale ≤ 0、未知插值、非整数请求 tick、两种 Change 分别遭权限拒绝，均无部分 Track 或 Revision。对照工程拒绝建轨。 |
| 历史与冲突 | Undo/Redo 前后逐项比对完整 Revision ID、Document 及同 tick SVG。两个客户端争用同一 base 和候选最多一次接受。覆盖取消、预览替换、重复接受、Undo/Redo 和项目重开后的迟到请求。 |
| 非回归 | Core 变更、Motion 语义及 Demo 源重制均超出本切片。固定 SHA 通过 Golden A/B、M/N/O、Spec 31/32、旧 Timeline HTTP、Studio 导入/保存/Phase 1 的回归，以及 Ruff format/lint、Pyright、全量 unittest、CLI 冒烟。下一轮 CI 报告附对应四格运行与浏览器证据。 |

本次规划在固定 main 运行了 78 项聚焦 unittest，覆盖 Golden A/B、Motion、Group/Easing、锚定、两套 Editor 与 Studio，全部通过。另用 Demo 001 的 Signal Group 工作快照验证了 `translate.x` 候选、FINAL 取样、单一子 Revision，以及 Undo/checkout 的精确快照恢复。首期新交互的浏览器验证属于实现验收。

## 8. 下一轮后续任务

1. 在首期验收后，复用同一 Session、Proposal 和预览/接受生命周期，在明确的整数 tick 为已有 Group Track 追加 `AddKeyframeChange`。以 tick 24 为首个后续验收点，检查排序、重复 tick 拒绝、保留原 Track 和首帧 ID、只增加一个 Revision，并比较线性与既有 smoothstep 的段内采样。
2. 将四通道的已有关键帧值编辑接入统一手势。复用 `SetKeyframeValueChange`、稳定结构缓存失效和精确身份，覆盖历史分支展示。受控位移和 Golden O 继续执行既有的 anchored 约束。
3. Group 完整闭环签收后，再按 R3 顺序安排 Style、Camera。关键帧移动或删除、修改既有插值类型、通用曲线、Group 组装扩展及视频研究各自另立范围。本轮沿用 Demo 001，无需制作同功能样片。
