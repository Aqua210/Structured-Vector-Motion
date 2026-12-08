# SVM R7 · Group Motion 已有关键帧改值契约

| 项目 | 记录 |
| --- | --- |
| 状态 | **FROZEN · 策划签收版本** |
| 派工基线 | `51dabfdcded91570ebb1321e0c653d48cffa037a` |
| 前置契约 | R5 §7（签收提交 `4c68db05a8716be4086baee6d8ccb4811da8e661`）及 R6（签收提交 `c877f0c9a28c6e357d2426cdbffc4643d14ea1bd`）。R5 §8 保留为历史证据索引。 [R5](group-motion-authoring-r1-frozen.md#7-r5-002-增补draft--待策划签收) · [R6 契约](group-motion-keyframe-authoring-r6.md) · [R6 签收记录](../planning/group-motion-r6.md#1-立项与契约签收) |
| 定稿依据 | 文档线草案 `c0eee45a07d8b83a215d7017d29bf361d0eebfb3`、固定基线源码及只读预审。 |

## 1. 范围与路由

普通 Studio 工程为既有 Group 数值 Track 的 `translate.x`、`translate.y`、
`rotation_degrees`、`scale` 提供已有键预览改值，包含 tick 0。使用同一 Studio
Session、会话锁、`ProposalAcceptor` 和一个 `SetKeyframeValueChange`。
此处的「多键位移」指**同一条 Group 位移 Track 有至少两枚键**；一次仍仅改选中的一枚。
Inspector 统一使用 `preview-edit-group-keyframe`，候选类型为 `group-keyframe-edit`。

| 场景 | UI / HTTP 路由 | 接受与兼容 |
| --- | --- | --- |
| 普通工程，Group 位移 Track 有至少两枚键 | `preview-edit-group-keyframe` 使用 Track、Keyframe ID 和原 tick。服务端用既有锚定契约保护同轨其余所有键。 | `mode: anchored`。经 `validate_anchored()` 验证，`accept-preview` 分发到 `accept_anchored()`。 |
| 普通工程，Group 单键位移，或任意已有键的 Group 旋转 / scale | 使用新 `preview-edit-group-keyframe`，明确绑定 Track、Keyframe ID 与原 tick。 | `mode: ordinary`。经 `validate()` 验证，`accept-preview` 复用普通 `ProposalAcceptor.accept()`。 |
| 旧 HTTP 调用 `track-keyframe` | 保留按 `track` + `tick` 定位已有数值键并直接提交的既有接口。在普通工程中，旧调用也可以直接改多键 Group 位移；兼容客户端仍可调用。 | R7 普通工程的 Group UI 只使用统一的预览命令。非 Group 的既有数值编辑保持原入口。 |
| 旧 HTTP 调用 `preview-keyframe` | 继续按 `track`、`tick` 定位已有多键 Group 位移及同轨锚点。保留原请求、响应和确定性候选 ID。 | 延续旧明确接受与无标识取消。R7 的新令牌规则仅适用于 `preview-edit-group-keyframe` 创建的候选。 |
| Phase 1 受控视频对照 | 新 R7 入口返回 400。既有 Group 多键位移沿用 `preview-keyframe`；直接 `track-keyframe` 对 Group 位移继续返回 400。原来允许直接改值的其它已有数值轨道仍走 `track-keyframe`。 | 延续受控快照、来源与范围校验，保持既有 `accept-preview` 分发。 |
| 首帧、后续新增、片段 | R1 `preview-create-group-track` 原子创建 Track 和 tick 0 首键；R6 `preview-add-group-keyframe` 在非零空白 tick 插入；片段保留独立入口和令牌。 | 继续使用各自已定义的确认、取消及错误规则。 |

实现依据为基线的 Studio 分发、锚定 Change 与前端路由。 [Studio 锚定入口](../../svm/studio.py#L673) · [旧直接改值入口](../../svm/studio.py#L721) · [当前 Studio 前端](../../editor/studio/studio.js#L339) · [锚定语义](../../spec/23-anchored-regeneration.md)

## 2. 请求与预览响应

沿用 Studio loopback HTTP `POST /api/action`。以下示例假定旋转 Track
已有 tick 24 的键。

```json
{
  "action": "preview-edit-group-keyframe",
  "revision": "revision:<accepted-head>",
  "track": "track:<existing-group-rotation>",
  "keyframe": "keyframe:<existing-key>",
  "tick": 24,
  "value": 22.5
}
```

| 字段 | 判据 |
| --- | --- |
| `revision` | 必填，已接受的完整当前 Revision ID。 |
| `track` / `keyframe` | 必填，非空 ID。服务端从已接受 Document 查找既有 Group 数值 Track 和其内指定键。目标 Group 必须存在并有 transform，通道须符合 §1。 |
| `tick` | 必填，`0..1_000_000` 的 JSON 整数，拒绝布尔、小数、浮点表示及字符串。必须精确等于指定键的原 tick，也是这次预览的取样位置。 |
| `value` | 必填，有限 JSON 数字，按既有 Core 数值规则规范化，拒绝布尔、字符串、null、非有限或无法规范化的数。规范化后与现值相同为 400；scale 必须大于 0 并通过 §5。 |

拒绝额外字段，例如插值、timebase、备用目标、移动后的键 tick 或任意 Change。
在锁内以已接受快照固定 base、Track、Keyframe、原 tick 和规范化值。两类 Proposal
的唯一 Change 均为 `SetKeyframeValueChange(track_id, keyframe_id, value)`。
按 §1 适用的 `ProposalAcceptor` 入口验证，再用独立 Runtime 准备候选、渲染和响应，
全部成功后发布 pending。 [Core 改值](../../svm/revisions.py#L83) · [Session 预览验证](../../svm/editor_motion.py#L212) · [验收入口](../../svm/proposals.py#L185)

预览 200 返回既有 state。下面仅展示相关字段。

```json
{
  "revision": "revision:<accepted-head>",
  "tick": 24,
  "document": {},
  "svg": "<accepted-final-svg>",
  "preview": {
    "id": "preview:studio:<token>",
    "kind": "group-keyframe-edit",
    "mode": "ordinary",
    "track": "track:<existing-group-rotation>",
    "keyframe": "keyframe:<existing-key>",
    "keyframe_tick": 24,
    "value": 22.5,
    "svg": "<candidate-svg>"
  }
}
```

顶层 Document、SVG、Revision 及历史标志描述已接受状态。`GET /api/state?tick=48`
可在新位置渲染同一候选，顶层 `tick` 变为 48。候选的标识、目标、`keyframe_tick`
和 value 保持绑定。旧锚定候选继续通过原响应字段投影，后端同样只使用暂存的原目标。

## 3. 显式接受、取消与历史

```json
{"action":"accept-preview","revision":"revision:<accepted-head>","preview":"preview:studio:<token>","tick":48}
```

接受的 `tick` 可选，沿用 Studio 的取样范围与默认 0。上述请求只在 tick 48 查看结果，
改值仍落在原 tick 24。两类 R7 候选确认均仅接收动作、Revision、候选标识和可选取样 tick。
额外字段返回 400，禁止从当前播放头或客户端参数重建 Proposal。锁内校验 head、base 与
当前候选，复核 Policy、候选安全性和取样响应；准备成功后由服务端接受原 Proposal。

成功返回 200、新 Revision 的 state、`preview: null`。只创建一个当前 head 的子
Revision，Document 的唯一变更是目标键的 value。原 Track/Keyframe ID、键 tick、
timebase、插值、来源及其它键保留。普通 Redo 路径清空，旧 Revision 与其他分支仍在
DAG。Undo 回到原父 Revision 和原值，Redo 到同一个已创建的子 Revision。

```json
{"action":"clear-preview","revision":"revision:<accepted-head>","preview":"preview:studio:<token>","tick":48}
```

R7 普通与锚定候选、R1/R6 普通候选及旧锚定候选共享活动编辑槽位。成功准备才替换
旧候选。两类 R7 候选每次成功签发独立会话令牌，重复同一编辑、导航回同一 head 或重开
同一快照也不复用失效令牌。取消 R7 候选须带当前令牌，只清该候选并回传 accepted
state。旧锚定无标识取消在旧候选上继续兼容。片段令牌及接受流程独立。
重复接受最多一次成功，迟到请求 409。正常导航、切换工程或成功改变 head 后旧编辑
候选失效。验证、Policy、求值或响应投影准备失败时，保留 head、Document、DAG、
撤销/重做路径、Runtime 和原活动预览。移除故障后可重试同一候选。 [会话发布边界](../../svm/editor_motion.py#L397) · [Revision 语义](../../spec/22-motion-revisions.md)

## 4. 错误与权限证据

业务错误沿用 `{"error":"…"}`。客户端以状态码判断。遵守 Studio 先校验请求 Revision
与 head 的现有冲突顺序。

| HTTP | 触发 | 验证入口 |
| --- | --- | --- |
| 400 | 请求畸形、字段缺失或额外字段、Track/Keyframe 不存在或不匹配、错误路由、非法数值、规范化后同值、不可渲染、R7 确认或取消缺少有效格式令牌。 | 正常 HTTP，以已打开的有效工程执行。另用真实受控对照入口验证 Phase 1 禁止新命令。 |
| 403 | 运行时 Policy 拒绝已注册 intent `("set_keyframe_value", track_id, keyframe_id)`。 | 普通 `open` 载入合法 deny 工程，以正常预览请求触发真实 Policy。接受拒绝用下述单独夹具。既有 HTTP 信任拒绝不作为 Policy 证据。 |
| 409 | 正常格式的 Revision 已过期，或候选已替换、取消、消费、失效、与当前活动候选或 base 不符。 | 正常 HTTP，不注入 Policy。两次确认同一候选时，包括刷新 Revision 后重发旧令牌的情形。 |

`set_keyframe_value` 同时属于公开 Schema 与 Core Policy。正常 deny 工程可用
`actor: "editor:studio"`、`effect: "deny"`、`actions: ["set_keyframe_value"]`、
`targets: ["<existing-track-id>"]`。先证实正常打开 200，再断言预览真实返回 403。
为独立验证接受阶段，可仅在夹具准备候选期间临时放行 Policy，撤除放行后，在同一
deny 快照上由真实 Policy 拒绝确认，原候选仍在。报告必须注明夹具注入点。R5/R6 的
`add_keyframe` 用例继续沿用其公开 Schema 400 与运行时快照 403 的各自验证边界。
[Schema](../../schema/svm-document-v0.1.schema.json#L306) · [Core Policy](../../svm/policies.py#L120) · [已登记 intent](../../svm/change_authority.py#L368) · [既有真实 Policy 测试](../../tests/test_motion_revision.py#L132)

## 5. 可渲染边界与保存

scale 采用 R5 §7.3 与 R6 的全区间前置检查，覆盖改值影响的插值区间、首末键保持段、
实际 Group 组合变换、成员几何、Camera、渲染与正常重开取景。正且有限仍需通过该检查。
位移和旋转复用 R6 的 Group 仿射与外层 Camera 组合保守界，以及普通重开的起始求值、
取景与 SVG 检查；保留 R6 对可用成员几何和已支持输入的边界。两条路径都在发布预览和
接受前验证，并能在各自的取样 tick 准备有效响应。当前帧可渲染而其它有效 tick 或
重开无法证明安全时返回 400，保持原会话。 [检查入口](../../svm/studio.py#L374) · [Scale 与仿射保守界](../../svm/studio_scale.py) · [R6 非 scale 验收记录](../planning/group-motion-r6.md)

保存读取顶层已接受的 `state.document`，正式导出读取顶层当前 FINAL `state.svg`。
候选 SVG 仅供预览。接受前及取消后保存仍是原键值，接受后保存包含新值。用普通
`open` 重开已接受文件，固定 viewBox、相同采样 tick 和渲染选项，逐项比较 Track/
Keyframe 身份及 FINAL SVG；正常打开可沿用已有自动取景。 [前端保存和导出](../../editor/studio/studio.js)

## 6. 验收与交接

| 编号 | 验收项 | 入口与判据 |
| --- | --- | --- |
| E1 | 请求与路由 | 用 Demo 001 / Spec 31 的工作副本覆盖四通道、tick 0 与非零已有键。统一新入口在单键位移、旋转、scale 路由普通 Proposal，在多键位移路由锚定 Proposal。锚定只改指定键并锁同轨其它键。 |
| E2 | 锁定意图与一次接受 | 预览 tick 24，拖到 48，再确认。保持原 Keyframe ID 和原 tick，响应取样 48。对比接受前后 Document，只目标键 value 变更；检查一个 Change、一个子 Revision，Undo/Redo 返回原父和同一子。覆盖两种现有 easing。 [Core 回归](../../tests/test_motion_revision.py) |
| E3 | 错误和权限 | 正常 HTTP 验 400、真实 Policy 的预览 403、替换或消费后的 409。接受 403 单独使用 §4 夹具，记录加载与注入边界。规范化同值例如 `1` 与 `1.0` 须拒绝，无写入。 |
| E4 | 原子性与令牌 | 覆盖预览失败保留旧候选、替换、取消、并发重复接受、重开同快照、Undo/Redo 后迟到请求。向接受和导航的求值/渲染阶段分别注入故障，逐项检查 DAG、Document、历史、Runtime 与活动预览；撤除故障后可重试。 [R5 历史夹具](../../tests/test_studio_group_motion_r5.py#L213) |
| E5 | Scale 与非 scale 反例 | 构造当前 tick 可渲染但其它有效 tick、Camera 组合或重开超域的有限值，检查预览及接受失败原子性；另测可渲染的正常正 scale、合法旋转和平移。 [R6 已有夹具](../../tests/test_studio_group_keyframes_r6.py#L509) |
| E6 | 保存、FINAL 与固定取景 | 正常 Studio UI 分别在活动预览、取消后和接受后保存并导出。重开后在目标和相邻区间、首末保持区间的代表 tick 比较同视口 FINAL SVG 与身份。 |
| E7 | 兼容和 Phase 1 | 复验普通工程旧 `track-keyframe` 的直接行为、旧 `preview-keyframe` 响应与确定性令牌、无标识取消及片段独立接受。在 Phase 1 复跑相同请求取消后再预览并使用第一次令牌接受，另验证受控对照拒绝新命令。R1 建轨原子写 tick 0，R6 非零插入规则保持。 [R6 兼容夹具](../../tests/test_studio_group_keyframes_r6.py#L701) · [受控对照与片段](../../tests/test_studio.py#L126) |

①策划将本文件的确切定稿提交 SHA 同时交③实践和④CI，⑤对最终同一候选独立评审。
CI 按文档 SHA 和实施 SHA 核对 E1–E7。此轮保留 Core、Schema、既有插值以及
Phase 1 D1 与 C G1 的独立门禁。
