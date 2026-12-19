# SVM R9 · Studio Fill 创作契约

| 项目 | 记录 |
| --- | --- |
| 状态 | **DRAFT · 待策划按完整提交 SHA 签收**。动作名和预览投影待签收。 |
| 固定基线 | `2fc3ff34720ffdf53eb609a0cc57f95836dca348` |
| 上游契约 | Spec 33 与 R8 §1–6。R8 已签收提交为 `9beef35c7dfc5a9bbe8e43b358fe3372a0dadabb`。 [Spec 33](../../spec/33-style-opacity-motion.md) · [R8 契约](style-opacity-authoring-r8.md) · [R8 签收记录](../planning/style-opacity-r8.md) |

## 1. 范围与路由

普通 Studio 工程可以编辑已有 `presentation.styles` 记录的 Entity 的离散 Fill 动画。
每个 Entity 最多一条目标为 `{"entity": entity_id, "property": "fill"}` 的 Track。
它的 `value_type` 为 `color`，`interpolation` 为 `hold`。取样只在临时 Document
上应用 Fill，保留已接受的基础 Style、Entity 身份、几何、opacity 及其它 Track。
R9 沿用 Spec 33 的离散颜色范围。 [Style Motion 核心规则](../../spec/33-style-opacity-motion.md)

`POST /api/action` 提议使用 `preview-edit-fill`。三个 operation 均使用同一 Studio
Session、会话锁与普通 Proposal。每个请求必填 `action`、`revision`、`operation`。
`revision` 为已接受的当前完整 Revision ID。下表列出各 operation 的其余允许字段。

| operation | 必填字段 | 可选字段 | 正式接受时的 Change |
| --- | --- | --- | --- |
| `create` | `entity` | `value`、取样 `tick`、`interpolation` | 顺序为 `CreateStyleTrackChange(track_id, entity_id, "fill", ticks_per_second, "hold")`、`AddKeyframeChange(track_id, keyframe_id, 0, value)`。同一事务。 |
| `add` | `track`、`tick`、`value` | 无 | 单项 `AddKeyframeChange(track_id, keyframe_id, tick, value)`。 |
| `edit` | `track`、`keyframe`、`tick`、`value` | 无 | 单项 `SetKeyframeValueChange(track_id, keyframe_id, value)`。 |

create 要求 Entity 存在、已有 Style 且无 Fill Track。省略 value 时读取该 Style 的
基础 fill，省略 interpolation 时使用 `hold`。显式 interpolation 只接受字符串
`"hold"`。create 的可选 tick 缺省为 0，仅用于预览取样，首键固定写 tick 0。

所有 tick 采用 Studio 范围内的 JSON 整数。create、edit 和响应取样使用
`0..1_000_000`，拒绝布尔、字符串、小数与浮点表示。add 使用
`1..1_000_000` 的空闲 tick，既可插入区间也可追加到末键后。即使 value 等于该
tick 原采样值，新的空闲键仍可添加。edit 通过同轨 Keyframe ID 查找原键，要求原 tick
和请求精确相等，允许改 tick 0。add 和 edit 只接收现有目标为 Entity Fill 的
`color`／`hold` Track，目标 Style 必须存在。opacity、其它 Track 或非 hold
目标返回 400。

缺失必填字段、未知 operation、额外字段返回 400。请求使用的 Entity、Track 和 Keyframe ID 必须为非空字符串，并指向当前已接受快照中的记录。客户端提供的 timebase、目标属性或服务端分配的 ID 一律视为额外字段。
请求体以外的动作及旧数值编辑继续按 §6 路由。
[Core 建轨](../../svm/revisions.py#L275) · [Core 加帧](../../svm/revisions.py#L401) · [Core 改值](../../svm/revisions.py#L83)

## 2. 颜色、身份与时间语义

- 色值按 `canonical_track_value()` 接收原始 JSON 字符串 `none`、`#RRGGBB` 或
  `#RRGGBBAA`。十六进制字母可大写、小写或混用。原字符串完整保存，大小写、长度和
  alpha 位都参与比较。拒绝 `NONE`、`#abc`、命名色、CSS 函数、首尾空白、null、
  布尔和数值。
- edit 的同值以 Core 字符串精确相等为准，完全相同返回 400。例如
  `#FF6B8A → #ff6b8a` 可提交，`#FF6B8A → #FF6B8A` 拒绝；六位颜色与显式
  八位 `FF` alpha 也各自保留原写法。Studio 的输入和投影应保留这些字符串语义。
- create 复用已有 Document timebase，即使当前动画无 Track，缺省时使用 Studio
  的 24 ticks/s。沿用 `CreateStyleTrackChange` 的版本规则，选择 `svm-motion@0.5`
  以承载 Style Motion，已有 `svm-motion@0.6` Camera Motion 版本保持。
  升级后仍须通过 Core 对全部既有轨道的验证，冲突返回 400。add/edit 保留既有版本、
  timebase、Track、目标、插值和来源。edit 也保留原 Keyframe ID、tick 和其它键。
- 新 Track ID 通过 R8 的生成规则由 Document 身份及 Fill 目标确定，使用独立
  `track:studio-fill-` 前缀。新 Keyframe ID 沿用服务端的 Track ID + 目标 tick
  确定性身份。对 Document 内的 Track ID 和同轨的 Keyframe ID 分别检查碰撞，使用
  首个可用的数值后缀 `-2`、`-3` 等。原 Proposal／Transaction 的确定性身份绑定
  base、operation、Track、Keyframe、目标 tick、原样 value 与 hold。取样 tick
  和一次性预览令牌仅用于会话。
- hold 取不晚于采样 tick 的最近键，左端包含，右端为下一键的 tick 且不包含该 tick。
  首键前取首键，末键后取末键。改已有键值按 Core 的时间区间规则影响对应保持段，
  首键还影响首键之前的钳制区间。

[Core 色值及取样](../../svm/motion.py#L586) · [Core 目标限制](../../svm/motion.py#L275) · [R8 身份生成](../../svm/editor_motion.py#L238) · [Core 版本规则](../../svm/revisions.py#L323)

## 3. Demo 002 请求与响应

以普通 `open` 打开 Demo 002。下列请求中的 Revision 和令牌占位符取自上一次
已接受 state 或本次预览，按 create、add、edit 顺序执行时，每次接受后更新 `revision`。

```json
{"action":"preview-edit-fill","operation":"create","revision":"revision:<head>","entity":"entity:a-face","tick":48}
```

```json
{"action":"preview-edit-fill","operation":"add","revision":"revision:<head>","track":"track:a-body-fill","tick":24,"value":"none"}
```

```json
{"action":"preview-edit-fill","operation":"edit","revision":"revision:<head>","track":"track:a-body-fill","keyframe":"keyframe:a-body-fill-0048","tick":48,"value":"#ff6b8a80"}
```

预览均返回 200 和现有 state。顶层 `revision`、`document`、`svg`、`undo`、`redo`
仍投影已接受状态。候选在 `preview` 中，以下为 add 的响应摘录：

```json
{
  "revision": "revision:<head>",
  "tick": 24,
  "document": {},
  "svg": "<accepted-final-svg>",
  "preview": {
    "id": "preview:studio:<token>",
    "kind": "style-fill",
    "operation": "add",
    "entity": "entity:a-body",
    "track": "track:a-body-fill",
    "keyframe": "keyframe:<server-generated-id>",
    "keyframe_tick": 24,
    "value": "none",
    "interpolation": "hold",
    "svg": "<candidate-svg>"
  }
}
```

| operation | 响应预期 |
| --- | --- |
| create | 顶层取样 tick 48。候选 Entity 为 `entity:a-face`，新 Track 和新 Keyframe ID 由服务端返回，`keyframe_tick=0`，`value="#FFF0D6"`。 |
| add | 读取上述候选。锁定 `track:a-body-fill`、新 Keyframe ID、tick 24 和 `none`。 |
| edit | 顶层取样 tick 48。保留 `keyframe:a-body-fill-0048` 和 `keyframe_tick=48`，`value="#ff6b8a80"` 原样返回。 |

三个候选的 `kind` 均为 `style-fill`，`interpolation` 均为 `hold`。
成功接受 add 后，tick 23 仍为 `#7C5CFC`，24 和 47 为 `none`，48 为
`#FF6B8A`。再接受 edit 后，48 和 95 为 `#ff6b8a80`，96 为 `#56C596`，
168 和 192 为末键 `#7C5CFC`。 [Demo 002 Document](../../demo/002-style-rhythm/scene.svm.json)

## 4. 候选、确认、取消与历史

复用 R8 的隔离候选和会话锁。服务端绑定当前 base 与原 Proposal，经
`ProposalAcceptor.validate()` 验证，使用独立 Runtime 准备当前取样响应及正常重开的
起始取景和渲染。全部通过才发布候选。`GET /api/state?tick=72` 重采样同一候选，
保留令牌、Track、Keyframe、目标 tick 和 value。R9 候选与现有普通和锚定编辑共享
活动编辑槽位，成功准备才替换旧候选。

```json
{"action":"accept-preview","revision":"revision:<head>","preview":"preview:studio:<token>","tick":72}
```

```json
{"action":"clear-preview","revision":"revision:<head>","preview":"preview:studio:<token>","tick":72}
```

R9 确认和取消只接受上列字段，tick 可省略并使用 Studio 默认 0。只有查看位置随
tick 改变。以上确认若指向 add 候选，仍只在 tick 24 写键。服务端在锁内复核 base、
head、候选令牌与 Policy，先准备响应，再用 `ProposalAcceptor.accept()` 接受原候选。
成功确认返回新 Revision 的 state、`preview: null` 和请求取样 tick。一个成功接受
只产生一个子 Revision。create 的两项 Change 一起发布。成功取消只清指定候选，返回同一
Revision 的已接受 state。取消过程中准备失败时原候选仍可确认或重试取消。

每次成功预览签发新会话令牌。成功替换、取消、接受、导航、切换工程或改变 head 后，
旧令牌失效。即使重开同一快照或重新准备同一编辑也不复用失效令牌。并发确认最多一次
成功。Undo 回到原父 Revision，Redo checkout 同一子 Revision；如果接受了另一编辑，
普通 Redo 路径清空，Revision DAG 保留历史节点。验证、Policy、求值、渲染、响应投影
或 Undo/Redo 准备失败时，head、Document、DAG、Runtime、历史路径和活动预览须与请求
前一致。故障排除后可重试。 [R8 生命周期](style-opacity-authoring-r8.md#3-候选响应和原子发布) · [Session 接受与导航](../../svm/editor_motion.py#L629) · [Studio 安全取样](../../svm/studio.py#L360)

## 5. 错误与权限证据

业务错误体沿用 `{"error":"…"}`。请求沿用 Studio 的 Revision 冲突检查顺序，测试按
状态码及未发布状态判断。

| HTTP | 条件 |
| --- | --- |
| 400 | 输入无效、目标无 Style、重复 Fill Track、非法颜色或插值、非 Fill 轨道、add tick 为零或重复、edit 同值或 ID/tick 不匹配、无法渲染、Phase 1 使用新入口，或确认/取消令牌缺失、空串、类型错误。 |
| 403 | 已到 Proposal 边界且 Policy 拒绝。HTTP 信任边界的 403 单独记录。 |
| 409 | Revision 过期、当前候选 base 不符，或非空候选 ID 已替换、取消、消费、失效或不匹配。用当前 Revision 重发旧令牌仍是 409。 |

| 已登记 intent | 普通 open 和配置边界 | 运行时 403 验证方式 |
| --- | --- | --- |
| `("set_keyframe_value", track_id, keyframe_id)` | 公开 Schema 与 Core Policy 均可配置。使用 actor `editor:studio`、deny 及已存在的 Fill Track ID 正常打开 200。 | 正常 edit 预览执行真实 Policy。单独测接受时，夹具仅在候选准备阶段临时放行，随后由真实 deny 拒绝确认。 |
| `("add_keyframe", track_id, keyframe_id)` | Core deny 支持此项，公开 Schema 普通打开该 deny 工程返回 400。 | 用 Core-valid deny 快照，仅在测试装载时绕过 Schema。add 可用已存在 Track ID；create 的首帧拒绝用 `targets: ["*"]`，因为新 Track 在 base 尚未存在。分别验证真实 Policy 预览和接受。 |
| `("create_style_track", entity_id, "fill")` | 已登记 Change intent。公开 Schema 与 Core deny 词表均无此项，配置该动作的普通 open 返回 400。 | 明确标记 Proposal Policy 注入夹具。先断言建轨和首帧两条真实 intents，再单独拒绝建轨 intent。分别覆盖预览与确认。 |

建轨的两条 intents 必须分别以独立用例拒绝，均保留原值、Revision 和活动候选，且
没有空 Track 或半写入。测试记录 HTTP 入口、新增夹具及注入位置。公开 Schema 与
Core Policy 词表沿用基线。 [Schema](../../schema/svm-document-v0.1.schema.json#L306) · [Core Policy](../../svm/policies.py#L51) · [Change intents](../../svm/change_authority.py#L368) · [R8 权限夹具](../../tests/test_studio_style_opacity_r8.py#L351)

## 6. Studio 保存与兼容

普通 Studio UI 在已接受 Document 上选择有效 Entity 或 Fill Track，为建轨、空闲非零
tick 加帧及已有键改值调用 §1 的预览路由。保存使用顶层已接受 `state.document`，
正式 SVG 导出使用顶层当前 FINAL `state.svg`。活动预览和取消后保存、导出都反映已接受
版本。接受后才可保存新 Track 或键。正常 `open` 重开文件，使用相同 tick、固定
viewBox 和相同渲染选项比较 FINAL SVG，核对 ID、原始色值与 hold。正常打开沿用既有
自动取景。 [Studio 保存与导出](../../editor/studio/studio.js#L1014)

已有 `track-keyframe` 保留对既有数值轨道的直接改值能力；Fill 仍从 R9 路由进入。
R8 opacity、R7 Group 改值、R6 非零加帧、R1 建轨及旧锚定、独立片段仍走各自入口。
Phase 1 受控对照下，三个 R9 operation 都返回 400，原允许的数值改值与锚定流程继续
按既有范围和来源校验执行。C R1-002 继续按上游 DRAFT 管理，C G1 与 Phase 1 D1 独立。
[旧数值入口](../../svm/studio.py#L765) · [R8 Phase 1 回归](../../tests/test_studio_style_opacity_r8.py#L483)

## 7. 验收表

| ID | 验收项 | 通过判据 |
| --- | --- | --- |
| F1 | 原子建轨与版本 | 普通 HTTP 以 Demo 002 的 `entity:a-face` 在取样 tick 48 建轨，核对缺省基础 fill、显式合法颜色、缺省或显式 hold。只产生一个子 Revision，两项 Change 含 tick 0 首键。覆盖缺 Style、重复 Track、非 hold、保留已有 timebase、缺省 24、旧版本升级与 Camera 版本保留。 [Core 事务](../../tests/test_style_motion.py#L53) |
| F2 | 补帧、改值与 hold | 按 §3 用 `track:a-body-fill` 加 tick 24、改 tick 48，并覆盖 edit tick 0。移动播放头到 72 后确认仍只写预览目标。断言 §3 的边界 tick、首尾钳制和 `none`／六位／八位颜色。验证大小写完整保留、仅大小写变化可接受、同字符串和非法颜色／数值／opacity 目标为 400，重复 tick 为 400。 |
| F3 | 权限与冲突 | 按 §5 区分普通 Schema、真实 Policy、仅装载绕过 Schema 和 Policy 注入。逐入口测 403 和首帧 wildcard 拒绝，另测正常 400、过期 Revision、替换／消费旧候选 409。 |
| F4 | 历史与失败原子性 | 普通 HTTP 覆盖显式取消、相同意图重复预览、同一快照重开、并发确认及 Undo/Redo。注入求值、渲染或投影故障，核对全部会话状态和 DAG；解除故障后可重试。 [R8 生命周期夹具](../../tests/test_studio_style_opacity_r8.py#L405) |
| F5 | 真实 Studio 与保存导出 | 在实际 Edge 的 Studio 界面走 Demo 002 三种操作，检查预览和已接受颜色。记录活动预览、取消后与接受后的保存／导出。用普通打开重开，在 §3 固定 tick 和相同 viewBox 核对 FINAL SVG 与原色字符串，验证基础 Style、几何、opacity 和其它 Track。 [R8 浏览器夹具](../../tests/studio_style_opacity_r8_edge.cjs) |
| F6 | 前轮回归 | 复跑 R1、R6、R7、R8、旧数值改值与片段。真实 Phase 1 对照拒绝 R9 三类请求，并保留原有允许的数值编辑、旧锚定及来源边界。 [R8 兼容夹具](../../tests/test_studio_style_opacity_r8.py#L465) · [片段回归](../../tests/test_studio.py#L126) |

策划签收本交付的完整文档 SHA 后，实践与 CI 使用该确切版本。验收记录绑定文档、
实施及测试提交，候选以同一实施 SHA 复核 F1–F6。
