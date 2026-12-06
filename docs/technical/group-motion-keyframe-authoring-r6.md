# SVM R6 · Group Motion 后续关键帧契约

| 项目 | 记录 |
| --- | --- |
| 状态 | **DRAFT · 待策划线按提交 SHA 签收**。新增命令与候选投影字段命名为提案。 |
| 派工基线 | `c3f02a69ef3b9b16e10d3a1e7b843be54a0f83cc` |
| 前置契约 | Group Motion 首期建轨及 R5 权限、历史、scale 全区间规则。策划已签收的 R5 §7 为 `4c68db05a8716be4086baee6d8ccb4811da8e661`，§8 为历史证据索引。 [R1 与 R5 §7](group-motion-authoring-r1-frozen.md#7-r5-002-增补draft--待策划签收) |
| 起草配置 | 沿用用户选定的独立 Codex 会话。运行时可确认 GPT‑6 家族，具体子型号与推理档位未公开。 |

## 1. 适用范围

Studio 在普通工程中给已接受 Document 上**已有的 Group 数值 Track**添加一枚后续
Keyframe。支持 `translate.x`、`translate.y`、`rotation_degrees` 和 `scale`。沿用同一
Studio Session、普通 Proposal 和既有 `ProposalAcceptor`。首期建轨与 tick 0 首帧仍走
`preview-create-group-track → accept-preview`。该功能保持既有关键帧改值、锚定预览与
片段接受入口，以及 Phase 1 受控对照工程的既有编辑范围。Core、Schema、timebase、
现有插值与 Document 格式沿用基线。 [Studio](../../svm/studio.py) · [首期契约](group-motion-authoring-r1-frozen.md) · [Spec 31](../../spec/31-group-transform-motion.md)

## 2. 预览请求与响应

请求经现有 Studio loopback `POST /api/action` 及会话锁处理。暂定动作
`preview-add-group-keyframe`，最终名称由策划签收。

```json
{
  "action": "preview-add-group-keyframe",
  "revision": "revision:<current-head>",
  "track": "track:<existing-group-track>",
  "tick": 24,
  "value": 0.25
}
```

| 字段 | 规则 |
| --- | --- |
| `revision` | 必填。使用已接受 state 的完整当前 Revision ID。 |
| `track` | 必填。在当前 Document 查找该 ID，从现有 Track 解析 Group、属性与数值类型。目标须为存在且含 transform 的 Group，属性为四类之一，`value_type` 为 `number`。 |
| `tick` | 必填，插入位置使用当前 Document 的整数 tick。Studio 支持 `1..1_000_000`（含两端）。拒绝缺失、0、负值、小数、浮点形式如 `24.0`、布尔和字符串。同轨同 tick 已有 Keyframe 时返回 400，即使提交同一数值。 |
| `value` | 必填，有限 JSON 数值，按 Core 数值规则规范化。拒绝布尔、字符串、null 和非有限或无法规范化的数。scale 还需满足 §5。 |

请求只含上述动作及字段。客户端提供新 Keyframe ID 或试图指定目标 Group、属性、
timebase 或 interpolation 覆盖现有 Track 时返回 400。空闲 tick 可以插在已有键之间，
也可以位于末键之后。该 tick 尚无关键帧时，即使数值恰好等于当前插值也允许显式插入。

服务端在锁内从当前 Revision 固定 Track、插入 tick 与规范化 value，以现有
`_keyframe_identity(track_id, tick)` 为确定性 ID 候选。若该 ID 已被同轨其他 tick
占用，按固定顺序选择第一个可用后缀（`-2`、`-3` 等），既有键保持原 ID。生成的
`keyframe:` ID 固定在候选内。普通 Proposal 的 Transaction 只含一项已登记 Change：

```text
AddKeyframeChange(track_id, keyframe_id, keyframe_tick, value)
```

先用 `ProposalAcceptor.validate()` 验证该候选，再以独立 Runtime 在插入 tick 准备
候选渲染与 state，全部成功后才发布 pending。200 响应沿用现有 state，以下为字段摘录：

```json
{
  "revision": "revision:<current-head>",
  "tick": 24,
  "document": {},
  "svg": "<accepted-final-svg>",
  "preview": {
    "id": "preview:studio:<session-token>",
    "kind": "group-keyframe-add",
    "track": "track:<existing-group-track>",
    "keyframe": "keyframe:<server-generated-id>",
    "keyframe_tick": 24,
    "value": 0.25,
    "svg": "<candidate-svg>"
  }
}
```

顶层 `document`、`svg`、`revision`、`undo`、`redo` 始终投影已接受状态。
拖动播放头后，`GET /api/state?tick=48` 可在 tick 48 取样同一候选；
`preview.id`、`track`、`keyframe`、`keyframe_tick` 和 `value` 保持不变。
每次成功预览签发新的会话级 `preview.id`，包括同一 head 上重做相同预览和重开同一
快照。取样 tick 和会话令牌不参与持久身份。 [Core AddKeyframeChange](../../svm/revisions.py#L401) · [会话与既有 ID 生成](../../svm/editor_motion.py) · [Spec 24](../../spec/24-motion-authoring.md)

## 3. 显式接受、替换与取消

```json
{
  "action": "accept-preview",
  "revision": "revision:<current-head>",
  "preview": "preview:studio:<session-token>",
  "tick": 48
}
```

接受时的可选 `tick` 沿用 Studio 取样规则（默认 0，范围 `0..1_000_000`）。
即使它是 48，以上候选仍在 **24** 插入。接受请求只提交确认标识和取样位置；尝试
传入 `track`、`keyframe`、`keyframe_tick` 或 `value` 改写 R6 候选时返回 400。
同一锁内检查请求 Revision、活动候选和其 base，再校验 Policy 和适用的 scale
范围，先准备候选响应，再经 `ProposalAcceptor.accept()` 提交原 Proposal。
验证、求值或响应投影准备失败时保留全部会话状态，可在错误排除后重试。

首次有效接受产生一个子 Revision，响应为新的 accepted state，`preview: null`。
同一键以预览中服务端生成的 ID 写入，按 tick 排序。既有 Track ID、目标、timebase、
插值的记录形式、既有来源记录、其他 Keyframe 的 ID/tick/value 及其他 Track 均保持原样。成功接受
清除普通 Redo 路径，旧 Revision 和兄弟结点仍在 DAG。Undo 回到该编辑的父 Revision，
Redo checkout 同一子 Revision。失败沿用 R5 §7.2 的准备后发布和无副作用规则。

```json
{
  "action": "clear-preview",
  "revision": "revision:<current-head>",
  "preview": "preview:studio:<session-token>",
  "tick": 48
}
```

R6 使用普通与锚定编辑共享的活动槽位。只有成功准备的编辑候选才替换旧候选；失败
预览保留旧候选。取消 R6 候选须提供当前 `preview.id`，成功仅清该候选并返回
accepted state。两次并发接受同一候选最多一次 200，其余 409。替换、取消、消费、
成功历史导航、工程切换或成功改变 head 后，迟到的确认与取消均不得写入或清除另一
活动候选。即使 head 又回到旧 ID，先前会话令牌仍失效。旧锚定候选继续走
`accept_anchored()`；片段使用自己独立的 `accept-segment` / `discard-segment`
流程。 [Studio 分发](../../svm/studio.py#L416) · [ProposalAcceptor](../../svm/proposals.py#L185)

## 4. 错误与权限证据

业务错误响应为 `{"error":"…"}`。客户端依赖状态码。

| HTTP | 触发条件 | 验证入口 |
| --- | --- | --- |
| 200 | 预览已准备、明确接受或取消成功。 | 普通 Studio HTTP 调用。 |
| 400 | 缺少字段或类型错误、目标 Track 缺失或不适用、同轨已有该 tick、数值或 scale 不合法、缺少或错误类型的候选标识，或尝试改写候选。Phase 1 受控对照工程的新增后续关键帧请求也返回 400。 | 正常 HTTP 输入验证、候选验证和受控对照夹具。 |
| 400 | 普通 `open` 载入在 `edit_permissions` 中声明 `add_keyframe` deny 的工程，公开 Schema 动作枚举拒绝。 | 正常 `open`，Schema 启用，保持原工程。 |
| 403 | 预览验证或显式接受时，运行时 Policy 拒绝 `("add_keyframe", track_id, keyframe_id)`。既有 HTTP 信任检查也可产生 403，权限测试应进入实际 Proposal 层。 | Core 有效的运行时快照，按下述夹具验证。 |
| 409 | 结构有效的 `revision` 已过期，或非空候选标识并非当前候选（含已消费、已取消、已替换、失效或当前无候选）。 | 正常 HTTP 请求，无 Policy 注入。 |

所有上述错误保留 head、已接受 Document、Revision DAG、历史导航路径与原活动
预览。请求的 Revision 已失配时遵守 Studio 的基线冲突判定顺序；刷新后重试用新的
accepted state，旧候选不得自动重放。

`add_keyframe` 已出现在 Core Policy 的动作词表，公开 Schema 仍不提供该配置。
运行时 403 测试使用 Core 有效的 deny 快照，只在夹具装载时绕过公开 Schema。
这里目标 Track 已存在，可用其确切 ID 作为 deny target，actor 使用 `editor:studio`。
预览 403 直接执行真实 Policy；为单独验证接受 403，可在准备已知候选时临时放行
Policy 接口，撤掉放行后以真实 deny 运行接受，并核对全部会话状态。该夹具只证明
运行时权限边界。R6 事务仅包含 `add_keyframe`，R5 首期建轨的双 intent 覆盖继续
独立验证。 [公开 Schema](../../schema/svm-document-v0.1.schema.json#L306) · [Core Policy](../../svm/policies.py#L51) · [已登记 intent](../../svm/change_authority.py#L395) · [R5 既有 HTTP 夹具](../../tests/test_studio_group_motion_r5.py#L343)

## 5. Scale 与保存导出

scale 的规范化数值必须严格大于 0。预览发布及显式接受前须对**该 Track 插入后的时间曲线**
执行 R5 §7.3 的可渲染检查，覆盖当前/插入 tick、受影响区间内的有效 tick、末键延伸
以及正常重开时的起始取景和渲染中间结果。插入可能同时影响前后两个插值段，成为
新末键时也会改变后续保持值。保守界须涵盖实际组合变换、成员几何、Camera 和取景。
仅数值有限、端点为正或少量抽样通过时，缺少全域证明仍返回 400。现有 Studio
scale 检查识别建轨和 Keyframe 改值，R6 实施须把 scale 的 `AddKeyframeChange` 接入
同一校验边界。 [R5 scale 规则](group-motion-authoring-r1-frozen.md#73-scale-全区间校验) · [现有检查入口](../../svm/studio.py#L365) · [范围校验](../../svm/studio_scale.py)

保存只从顶层 `state.document` 读取已接受快照，正式 SVG 导出取顶层当前 FINAL
`state.svg`。未接受、失败或已取消候选均不得出现在保存文件或正式导出中。
成功后将已接受文件通过普通 `open` 重开，验证轨道及 Keyframe 身份、插值和采样值。
正式验收使用同一组 tick、固定 viewBox 和相同渲染选项，比较 FINAL SVG；正常打开
允许沿用既有自动取景。 [Studio 前端保存与导出](../../editor/studio/studio.js#L913)

## 6. 实施与验收交接

以下为签收后的验收要求。链接给出派工基线上的 Core 或 Studio 参考，R6 新入口须以
实施候选 SHA 执行。

| 编号 | 验收项 | 入口与通过条件 |
| --- | --- | --- |
| A1 | 四通道及插入粒度 | 普通 HTTP，从 Demo 001 和 Spec 31 的工作副本覆盖四个已有数值 Track，包含区间内插入和末键后插入。预览无写入，接受只提交一个 `AddKeyframeChange` 和一个子 Revision；保留同轨其它键与两种既有插值。 [Core 插入测试](../../tests/test_motion_authoring.py#L54) |
| A2 | 锁定意图 | 普通 HTTP，预览 24、播放头取样 48 再接受。验证候选 ID 与插入意图稳定，响应取样在 48、文档只在 24 插入。拒绝确认请求携带覆盖字段。 |
| A3 | 400、403、409 | 普通 HTTP 分别覆盖非法/重复 tick、非法值、非 Group Track、正常 open 的 Schema 拒绝以及过期或失效候选。另按 §4 运行时快照测预览和接受的真实 Policy 403；报告明确夹具注入位置。 [R5 权限与冲突测试](../../tests/test_studio_group_motion_r5.py#L343) |
| A4 | 候选生命周期及历史 | 普通 HTTP 覆盖替换后旧确认、取消后迟到确认、并发重复接受、Undo/Redo、同一快照重开。注入导航求值和渲染失败，检查原预览仍可接受，撤除故障后重试。 [R5 历史夹具](../../tests/test_studio_group_motion_r5.py#L213) |
| A5 | Scale 全区间 | 普通 HTTP 覆盖非正值、正而有限但其它有效 tick 或重开中间结果不可渲染的候选、正常正值。负向至少有一例在插入点本可渲染而其它时点超域。分别检查预览及接受边界无部分发布，必要时用最小故障夹具隔离接受机会。 [R5 scale 夹具](../../tests/test_studio_group_motion_r5.py#L280) |
| A6 | 保存、正式导出与固定取景重开 | 正常 Studio UI 在候选活动、取消后与接受后各保存和导出。打开已接受版本，固定同一 viewBox 及选项，检查插入 tick、相邻区间内 tick、末端保持和 FINAL SVG。 |
| A7 | 已有功能与 Phase 1 | 普通建轨仍原子写 tick 0；普通与锚定预览、片段接受入口保持兼容。Phase 1 受控对照拒绝 R6 新增动作且无写入，已有关键帧值编辑仍走既定范围。 [普通与锚定](../../tests/test_studio_group_authoring.py) · [片段及受控对照](../../tests/test_studio.py#L126) |

策划线签收命名与接口 SHA 后，实践线接入现有 Studio 路径，CI 固定文档与实施 SHA
独立验收。上游 main 入库由策划线处理。C R1-002 的 DRAFT 状态及其 G1 与 Phase 1 D1
分别沿用各自门禁。
