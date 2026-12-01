# R4-001 · Group Motion Authoring R1 冻结命令契约

| 项目 | 记录 |
| --- | --- |
| 契约 | `group-motion-authoring@0.1` · R1 |
| 状态 | **FROZEN · 策划线技术签收**，供实践线与 CI 按同一提交实施和验收 |
| 审批范围 | 用户在 R4-001 已批准的首期四通道建轨，范围止于初始 Keyframe、预览、显式接受和既有历史交互 |
| 固定基线 | `a5ee60e70d05a49c7433114eb0d33986cbac6280` |
| 决策来源 | [R4 策划稿](../planning/group-motion-authoring-r1.md) `7d2ea3636d44bc2546f818050b06c1594e26b9db`，对照文档线草案 `4690e01f3c1691df79953244b92da8c73621d38f` 的 `docs/technical/group-motion-authoring-contract.md` |
| 权限 | 文档草案将实施门禁交给策划线签收。本记录是策划线对接口的技术批准，项目的 PR 审查、CI 和集成审批分别记录。 |

## 1. 决议

R1 的实际命令为 **`preview-create-group-track` → `accept-preview`**，取消沿用 `clear-preview`。Studio 作为产品入口，委托现有 `DocumentEditorSession`，每个打开的项目使用该实现持有一份 Store、导航状态和候选。严禁另建 Session 或绕开 `ProposalAcceptor`。已登记的 Core Change、Spec 31/32、Motion 语义和格式冻结。

草案的 `create-group-transform-track` 一步直接接受方案及客户端分配的 `track`、`keyframe`、`ticks_per_second` 不进入 R1 API。服务器持有候选、从当前文档确定 timebase 并分配 ID。草案的后加帧和改值命令是后续设计，R1 延续当前已有改值行为。本契约对首期命令取代草案约定。

## 2. 建轨预览

`POST /api/action` 使用 Studio 现有的 loopback Handler、请求校验和会话锁。

```json
{
  "action": "preview-create-group-track",
  "revision": "revision:<current-head>",
  "tick": 24,
  "group_id": "group:<existing-id>",
  "property": "translate.x",
  "value": 0.25,
  "interpolation": "ease-in-out"
}
```

| 字段 | 合同 |
| --- | --- |
| `revision` | 必填，已接受的完整 Revision ID，必须等于当前 head。 |
| `tick` | 可选，默认 0。Studio 的整数取样位置，范围 0–1,000,000，拒绝布尔值。首帧始终写入 **tick 0**，与取样位置独立。 |
| `group_id` | 必填，已接受 Document 上存在且已有静态 `transform` 的 Group ID。 |
| `property` | 必填，`translate.x`、`translate.y`、`rotation_degrees`、`scale` 之一。该 `(group_id, property)` 尚无 Track。 |
| `value` | 可选。显式值须为有限 JSON 数字，拒绝布尔、null、字符串和非有限值。省略时读取已接受 Group 的静态分量。平移来自 `transform.translate.x/y`，旋转和 scale 来自同名字段。Scale 严格大于 0。 |
| `interpolation` | 可选，默认 `linear`。另一合法值为 `ease-in-out`。新 Track 记录选定插值。已有 Track 的记录、兼容性及动画版本升级按 Core 规则处理。 |

timebase 采用已接受 Document 里现有的有效 timebase，即使暂时没有 Track。缺省时用 24 ticks/s。客户端试图提交 Track ID、Keyframe ID、初始 tick 或 timebase 覆盖值时返回 400。受控视频对照模式使用既有有限编辑权限，创建请求返回 400。

Session 在锁内读取基线，生成 `track:` 与 `keyframe:` ID，构建**一个普通 Proposal**。它的 Transaction 严格按下列顺序包含两个 Change。

```text
CreateGroupTransformTrackChange(track_id, group_id, property, timebase, interpolation)
AddKeyframeChange(track_id, keyframe_id, 0, initial_value)
```

两个 Change 各自通过既有 Policy 和 Change Authority。沿用 Studio 的编辑 actor，并用 `ProposalAcceptor.validate()` 验证整份候选，然后独立渲染。候选预览通过后再发布 pending。普通建轨候选采用独立 Runtime，避免复用旧结构的 Frame 条目。Track、Keyframe 与事务身份按规范化的编辑意图生成。取样 tick 和短期预览标识只属于会话交互，禁止进入持久身份或内容哈希。

## 3. 状态及响应

预览和普通取样复用 Studio 的 state 响应。下面是稳定的字段摘录。未展示的现有字段保持兼容。

```json
{
  "revision": "revision:<current-head>",
  "tick": 24,
  "document": {},
  "svg": "<accepted-frame-svg>",
  "undo": false,
  "redo": false,
  "groupTrackTargets": {
    "group:<existing-id>": {
      "translate.x": {"track": null, "value": 0}
    }
  },
  "preview": {
    "id": "<current-preview-id>",
    "kind": "group-track-create",
    "svg": "<candidate-frame-svg>",
    "group_id": "group:<existing-id>",
    "property": "translate.x",
    "track": "track:<new-id>",
    "keyframe": "keyframe:<new-id>",
    "value": 0.25,
    "interpolation": "ease-in-out"
  }
}
```

- 顶层 `document`、`svg`、`revision`、`undo` 和 `redo` 始终描述已接受状态。候选只出现在 `preview`，没有有效候选时是 `null`。播放头可重采样候选，保持同一个 `preview.id`。用静态基值建首帧时，候选 SVG 可以和基线相同。
- `groupTrackTargets` 从已接受快照投影。每个可编辑的现有静态 Group 按四通道报告 `{track, value}`，`track` 为已有 ID 或 `null`，`value` 为静态基值。前端只对 `track: null` 提供创建入口。对照模式返回空映射，已有轨道照常列出。
- `preview.id` 对每次成功签发的普通候选唯一，在重开同一快照、重新预览同一编辑时也不可复用。它与持久 Proposal ID、Track ID、Keyframe ID 和 Revision ID 的责任不同。新接口接受该临时标识，Track/Keyframe ID 保持预览与最终接受一致。保存和导出继续取已接受状态，正式导出使用当前 FINAL。

## 4. 显式接受、取消和并发

```json
{"action":"accept-preview","revision":"revision:<current-head>","tick":24,"preview":"<current-preview-id>"}
```

同一锁内按当前 head、pending 的标识及其 base 校验。以接受请求的取样 tick 试渲染已存候选并准备投影，成功后用 `ProposalAcceptor.accept()` 接受同一个普通 Proposal。请求只负责确认，接受时禁止用浏览器参数重建候选。首个有效接受将 Track 与初始 Keyframe 一次写入一个真实子 Revision。响应为正常 state，其中 `revision` 是新的完整 Revision ID，`document` 含两项，`preview` 为 `null`，普通 Redo 路径清空。失败的验证、权限、候选求值或渲染使已接受快照和 DAG 保持原状。重新接受已消费候选返回 409。

```json
{"action":"clear-preview","revision":"revision:<current-head>","tick":24,"preview":"<current-preview-id>"}
```

普通建轨取消要求当前候选标识。成功只移除该候选并返回 accepted state。普通和 Studio 锚定编辑共享一个活动编辑预览位置，最近一次**成功**准备才替换旧候选。失败、过期或不同客户端的迟到请求不得清除另一有效候选。成功 checkout、切换工程、接受或发生其他成功改变 head 的操作使普通建轨候选失效。撤销建轨回到原快照，重做 checkout 同一子 Revision。撤销后接受另一个编辑会清普通 Redo 路径，既有兄弟节点留在真实 DAG。

| HTTP | 触发条件 |
| --- | --- |
| 200 | 预览通过、接受成功或当前候选成功取消。 |
| 400 | 参数缺失或类型错误、未知通道或 Group、无 transform、目标重复、非法值或插值、在对照模式尝试建轨，以及现有文档或候选验证错误。活动普通候选缺标识的取消也返回 400。 |
| 403 | 既有请求信任边界或 Proposal Policy 拒绝，例如建轨或加首帧任一个 Change 未获授权。 |
| 409 | `revision` 与 head 不符，或请求所指候选已被替换、取消、消费、失效或和当前候选不符。格式正确的标识即使当前没有 pending 也按过期处理。 |

业务错误沿用 `{"error":"…"}`，客户端依赖状态码并刷新已接受状态，无需匹配本地化文案。可变状态检查与接受由服务端锁覆盖，前端串行操作仅改善交互。

## 5. 已有锚定与媒体兼容

Studio 继续接受现有 `preview-keyframe` 请求。已有 Group 位移候选保持 `preview.id`、`preview.svg`、`preview.track`、`preview.keyframe` 的原有投影及锚点检查，接受仍分发到 `accept_anchored()`。普通建轨的 `preview.kind` 区分新记录，服务器根据暂存的候选类型分发权限。前端在有编辑预览时给 `clear-preview` 传当前 `preview.id`。旧的无标识取消对锚定预览及既有片段流程仍可用，不能清除普通建轨候选。视频片段的独立 `accept-segment` 流程沿用原有来源及权限校验。旧 Editor 的 Golden O 保持按冻结锚定合同接受 sibling Revision 的能力。

## 6. 交接和门禁

- 实践先用 Demo 001 的 Signal Group 验证 `translate.x`，从既有 Spec 31 示例的内存副本覆盖余下三通道。初始 tick 0、目标唯一、默认或既有 timebase、正 scale 和两种现有插值均需经同一入口覆盖。给三条已存在轨道建重轨必须拒绝。 [Demo 001](../../demo/001-group-motion/README.md) · [Spec 31 示例](../../examples/023-group-transform-motion.svm.json)
- CI 固定本契约提交与实施 SHA，断言只产生一个子 Revision、预览和取消无写入、选定 ID 一致、两项权限任一不足都无写入。并发测试包含相同 head 上替换/取消/重复接受，以及 Undo/Redo 和同快照重开后迟到的确认。检查普通/锚定分发和正式导出来源。
- 审查核对唯一 Session、Core 边界和已合并 Studio 功能回归。追加或改值的统一新命令、Style、Camera 与新插值另安排。 [AGENTS.md](../../AGENTS.md) · [Spec 31](../../spec/31-group-transform-motion.md) · [Spec 32](../../spec/32-easing-interpolation.md) · [Core Change](../../svm/revisions.py) · [Studio](../../svm/studio.py)
