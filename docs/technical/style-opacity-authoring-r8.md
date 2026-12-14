# SVM R8 · Studio Opacity 创作契约

| 项目 | 记录 |
| --- | --- |
| 状态 | **DRAFT · 待①策划按完整提交 SHA 签收**。动作和投影字段为本轮提案。 |
| 派工基线 | `5103840f3ef6ee7aa6f474a77865576bdb98ccae` |
| 依据 | [Spec 33](../../spec/33-style-opacity-motion.md) 与 [R7 冻结契约](group-motion-keyframe-edit-r7.md)。R7 签收 SHA 为 `cfa146d1392680a00abbda4a1df2188f50beb2bb`。 |
| 执行配置 | 按用户选择使用当前 Codex 会话。可确认 GPT‑6 家族，具体子型号和推理档位未公开。 |

## 1. 范围与路由

R8 在普通 Studio 工程中为已接受 Document 内**已有 `presentation.styles` 记录**
的 Entity 创作数值 opacity 动画。目标为 `{"entity": entity_id, "property": "opacity"}`，
每个 Entity 最多一条该目标的 Track。轨道投影以已接受 Document 为准，继续沿用
Spec 33 的采样语义。Style 基值、fill、stroke、构造几何及其它 Track 保留原状。
离散 fill、Camera 与新增 Style 记录各走自己的交付。

`POST /api/action` 沿用 Studio 请求检查、同一 Session 和会话锁。下表的
`preview-edit-opacity` 是统一入口的提案，三个 operation 均创建普通 Proposal。

| 路由 | 请求特有字段 | 进入条件与候选 Change |
| --- | --- | --- |
| `preview-edit-opacity` / `create` | 必填 `entity`，可选 `tick`、`value`、`interpolation`。 | Entity 存在并有 Style，且无 opacity Track。按顺序提交 `CreateStyleTrackChange(track_id, entity_id, "opacity", ticks_per_second, interpolation)` 和 `AddKeyframeChange(track_id, keyframe_id, 0, value)`，同一事务。 |
| `preview-edit-opacity` / `add` | 必填 `track`、`tick`、`value`。 | Track 为现有 opacity 数值轨道，目标 tick 为非零空闲键位。单项 `AddKeyframeChange`。 |
| `preview-edit-opacity` / `edit` | 必填 `track`、`keyframe`、`tick`、`value`。 | Track 为现有 opacity 数值轨道，键 ID 属于该 Track，原 tick 与请求一致。单项 `SetKeyframeValueChange`。tick 0 可改值。 |
| `accept-preview` / `clear-preview` | 必填 `preview`，可选 `tick`。 | 确认或取消服务器持有的候选。请求 tick 仅控制响应取样。 |
| 旧 `track-keyframe` | 沿用按 Track 与已有 tick 的旧请求。 | 已允许的数值改值保留其直接提交语义。普通工程的 R8 opacity UI 走统一预览入口。 |
| Phase 1 受控对照 | 新 opacity 预览入口的三个 operation 均返回 400。 | 既有允许的 `track-keyframe`、Group 位移锚定及受控来源校验继续按原分发；片段独立确认。 |
| R1/R6/R7 | Group 建轨、加帧、统一改值和旧锚定命令按已签收契约。 | 继续使用各自响应、锚定或普通接受与候选规则。 |

[Core 建轨与加帧](../../svm/revisions.py#L275) · [现有 Studio 分发](../../svm/studio.py#L445) · [旧数值入口](../../svm/studio.py#L724) · [R6](group-motion-keyframe-authoring-r6.md) · [R7](group-motion-keyframe-edit-r7.md)

## 2. 请求、身份与版本规则

三个 operation 都要求 `action`、`operation` 和当前已接受的完整 `revision`。
只接受 §1 相应行的字段。客户端覆盖新 ID、保留的 timebase 或目标属性均返回 400。
`tick` 是 `0..1_000_000` 内的 JSON 整数，拒绝布尔、字符串、小数与浮点形式。
create 的可选 tick 默认 0，**只决定预览取样**；首个 Keyframe 始终写在 tick 0。
add 的 tick 必须大于 0，并作为插入和首次取样位置。edit 的 tick 同时定位原键和
首次取样位置。

```json
{"action":"preview-edit-opacity","operation":"create","revision":"revision:<head>","entity":"entity:a-face","tick":24,"interpolation":"linear"}
```

```json
{"action":"preview-edit-opacity","operation":"add","revision":"revision:<head>","track":"track:halo-opacity","tick":12,"value":0.45}
```

```json
{"action":"preview-edit-opacity","operation":"edit","revision":"revision:<head>","track":"track:halo-opacity","keyframe":"keyframe:halo-opacity-0024","tick":24,"value":0.55}
```

- create 省略 value 时取已接受的 Style 基础 opacity；显式 `null` 属非法输入。新 Track
  默认 `linear`，可显式选择 `ease-in-out`。所有 value 均为有限 JSON 数值，按 Core
  数值规则规范化，范围闭区间 `[0,1]`；布尔、字符串、非有限数或无法规范化的数返回
  400。edit 规范化后同值返回 400；add 在空闲 tick 插入当前采样值仍是有效的显式加帧。
- create 优先使用当前 Document 的既有有效 timebase，即使当前没有 Track；缺省时沿用
  Studio 默认 24 ticks/s。由 `CreateStyleTrackChange` 处理 Motion 语义升级，目标
  为 `svm-motion@0.5`，已有 Camera 版本 `svm-motion@0.6` 保持。升级后的候选必须
  通过 Core 对整个 Document 的验证；失败返回 400，保留基线。add/edit 复用既有版本、
  timebase、目标、插值及来源记录。
- 服务端为 create 按 Document 和 Entity 的 opacity 目标生成确定性的 Track ID，按
  Track 与目标 tick 生成新 Keyframe ID；add 只生成 Keyframe ID。按 Core 的身份作用域
  查重，遇到既有 ID 时择第一个可用的确定性后缀，避免覆盖。edit 使用现有 ID，保留
  该键 tick、其它键与轨道属性。预览元数据中的目标、ID、目标 tick 和规范化值固定。
  取样 tick、会话令牌独立于持久身份。

[Core 版本和 timebase](../../svm/revisions.py#L323) · [Core opacity 验证](../../svm/motion.py#L320) · [Core 改值](../../svm/revisions.py#L83) · [Demo 002 Document](../../demo/002-style-rhythm/scene.svm.json)

## 3. 候选、响应和原子发布

在锁内用 `ProposalAcceptor.validate()` 验证基于当前 Revision 的普通 Proposal。
用独立候选 Runtime 准备当前取样响应与正常重开所需的渲染；准备成功才发布活动候选。
该候选保存原 Proposal。预览 200 沿用 Studio state（以下为 add 响应摘录）：

```json
{
  "revision": "revision:<head>",
  "tick": 12,
  "document": {},
  "svg": "<accepted-final-svg>",
  "preview": {
    "id": "preview:studio:<token>",
    "kind": "style-opacity",
    "operation": "add",
    "entity": "entity:halo",
    "track": "track:halo-opacity",
    "keyframe": "keyframe:<server-generated-id>",
    "keyframe_tick": 12,
    "value": 0.45,
    "interpolation": "ease-in-out",
    "svg": "<candidate-svg>"
  }
}
```

三个 operation 共用投影形状。create 的 `keyframe_tick` 为 0，edit 回显已有键的原
tick 和 ID。顶层 document、revision、svg、undo、redo 均来自已接受状态。
`GET /api/state?tick=48` 重采样同一个候选，保留候选 ID 与原目标。确认和取消示例：

```json
{"action":"accept-preview","revision":"revision:<head>","preview":"preview:studio:<token>","tick":48}
```

```json
{"action":"clear-preview","revision":"revision:<head>","preview":"preview:studio:<token>","tick":48}
```

两条命令的 tick 可省略，沿用 Studio 默认 0。R8 候选的确认与取消只接收上述字段。
确认在锁内复核 head、base、当前令牌、真实 Policy 和候选响应，准备好后调用
`ProposalAcceptor.accept()` 提交原 Proposal。示例在 tick 48 查看结果，键仍只写
tick 12。成功返回 200、新 Revision 的 state 和 `preview: null`。create 的两项 Change
在同一个子 Revision 中生效；add 只插一键；edit 的 Document 差异只有目标键 value。
Undo 回到原父 Revision，Redo checkout 同一个子 Revision。成功接受清普通 Redo 路径，
保留既有 DAG。

R8 每次成功预览签发独立、会话级令牌，共用既有活动编辑槽位。仅成功准备可替换前一个
候选。成功取消仅清匹配候选，返回当前已接受 state，无 Revision 写入。正常切换工程、
历史导航、替换、成功改变 head 或接受后，旧令牌失效；即使重开相同快照或以原输入
再次预览也签发新令牌。同一候选的重复确认最多一次成功。先准备后发布，验证、Policy、
渲染、响应投影或历史导航失败时保留 head、Document、Revision DAG、Runtime、
Undo/Redo 路径和原活动预览。片段使用独立状态与令牌。
[Proposal 验证与接受](../../svm/proposals.py#L185) · [R7 发布边界](group-motion-keyframe-edit-r7.md#3-显式接受取消与历史)

## 4. 错误与权限证据

业务错误体沿用 `{"error":"…"}`。按现有 Studio 顺序核对请求 Revision 与 head，
客户端按状态码处理。

| HTTP | 触发 | 验证方式 |
| --- | --- | --- |
| 400 | 无效字段/类型/枚举、缺 Style、已存在 opacity Track、add tick 为零或重复、edit ID 与原 tick 不符、规范化同值、不可渲染、Phase 1 调用新命令、确认/取消缺少令牌或格式非法。 | 正常 Studio HTTP。普通 open 的 Schema 400 另见权限表。 |
| 403 | 已进入真实 Proposal 边界后 Policy 拒绝。HTTP 信任检查的 403 单独记录。 | 对照下表，分别执行预览与显式接受，断言无部分写入。 |
| 409 | 当前 Revision 过期，合法形态的令牌已替换、消费、取消、失效或与活动候选/base 不匹配。 | 正常 HTTP；用当前 Revision 重发旧令牌亦须被拒绝。 |

| Change intent | 公开 Schema / Core Policy | 运行时 403 验证 |
| --- | --- | --- |
| `("create_style_track", entity_id, "opacity")` | 已登记；公开 Schema 和 Core deny 动作词表均无 `create_style_track`。普通 open 带该 deny 返回 400。 | 在 Proposal Policy 层注入拒绝夹具，先断言真实建轨 intent 再拒绝。明确标记夹具，逐入口核对预览和接受。 |
| `("add_keyframe", track_id, keyframe_id)` | Core deny 词表含此项，公开 Schema 无此项；普通 open 带该 deny 返回 400。 | Core-valid deny 快照仅在测试装载时绕过 Schema，随后执行真实 Policy。独立加帧用既有 Track ID 作 target；建轨首帧的 Track 在 base 尚不存在，使用 `targets: ["*"]` 隔离验证第二个 intent。 |
| `("set_keyframe_value", track_id, keyframe_id)` | 公开 Schema 与 Core deny 词表均允许。 | 用 `actor: "editor:studio"`、`effect: "deny"` 和既有 Track ID 配置合法工程，正常 open 返回 200，再以真实 Policy 验证预览 403。 |

对合法 deny 快照的接受阶段，可仅在准备阶段临时放行，再撤掉放行并由真实 Policy
拒绝正式接受；保留候选和旧状态。建轨的两条 intent 必须分别被拒绝一次，均无空
Track 或半写入。既有词表与 Core 权限模型沿用基线。
[Schema](../../schema/svm-document-v0.1.schema.json#L306) · [Core Policy](../../svm/policies.py#L51) · [已登记 intents](../../svm/change_authority.py#L368) · [R6 权限夹具](../../tests/test_studio_group_keyframes_r6.py#L390) · [R7 真实 Policy](../../tests/test_studio_group_keyframe_edit_r7.py#L172)

## 5. 保存、正式导出与重开

保存读取顶层已接受 `state.document`，正式 SVG 导出读取顶层当前 FINAL
`state.svg`。活动候选期间和取消后，保存文件、正式 SVG 仍反映已接受内容。
接受后才含新 Track 或键值。正常 `open` 重开保存文件，固定同一组 tick、viewBox
及渲染选项比较 FINAL SVG，核对 Track、Keyframe ID、值与 interpolation。正常
打开可重新取景。opacity 的采样只影响临时样式，不改几何、基础 Style、fill 或
其它通道。端点 1 的 SVG 若按规则省略 opacity 属性，仍按等价的渲染语义检查。
[前端保存/导出](../../editor/studio/studio.js#L953) · [Spec 33](../../spec/33-style-opacity-motion.md)

## 6. 验收表

| ID | 验收项 | 入口与判据 |
| --- | --- | --- |
| O1 | 原子建轨及时间基准 | 普通 HTTP，用 Demo 002 的 `entity:a-face` 建轨，预览 tick 24 仍写 tick 0。测省略 value、显式 0/1、两种插值、保留已有 timebase、无 timebase 时用 24，以及旧版本升级和 Camera 版本保留。接受只增一个 Revision、两项 Change；无 Style/重复轨道拒绝。 [Core 事务](../../tests/test_style_motion.py) |
| O2 | 加帧、改值和锁定意图 | 普通 HTTP，用 `track:halo-opacity` 加 tick 12、改 tick 24 和 tick 0。预览后拖到 48 确认，验证 keyframe_tick 与 ID 不漂移。重复 tick、错误键 ID/tick、同值、越界或布尔均 400。成功一次只加一键或改该键 value。 |
| O3 | 权限层和冲突 | 按 §4 区分正常 Schema 拒绝、合法 deny 工程、Core-valid 装载夹具及 Policy 注入夹具。分别覆盖三个 intent 与两个阶段；替换、取消、重开同一快照和重复确认后用旧令牌返回 409。 |
| O4 | 历史与失败原子性 | 普通 HTTP 覆盖 Undo/Redo、并发重复接受、取消或替换保留其它候选规则，分别注入预览、接受、导航的求值或渲染错误，核对会话状态与 DAG、撤去故障重试。 |
| O5 | 保存、FINAL 与固定取景 | 普通 Studio UI 在预览期间、取消后和接受后保存与导出，重开已接受版本，比较目标 tick、相邻区间和首末保持的固定取景 FINAL SVG，同时确认基础 Style、fill、其它轨道与几何身份保留。 |
| O6 | 回归 | 旧数值改值路径、Phase 1 受控入口、R1 tick 0、R6 加帧、R7 改值/锚定和独立片段流程。受控工程的 R8 三类请求均拒绝并保留原状态。 [R7 Phase 1 夹具](../../tests/test_studio_group_keyframe_edit_r7.py#L387) · [片段](../../tests/test_studio.py#L126) |

①策划签收完整文档 SHA 后交③实践和④CI，⑤可先按本节只读预审。各线以同一签收 SHA
验收。C G1 和 Phase 1 D1 沿用各自门禁。
