# SVM R10 · Studio Camera 创作契约

| 项目 | 记录 |
| --- | --- |
| 状态 | **DRAFT · 待策划按完整提交 SHA 签收**。 |
| 固定上游 main | `c7b765dab74e312d2ca271a5f540283bd409b6fc` |
| 五线共同基线 | `41d56a3fafcf3248d0b2e911b06d884e762dbbe5`（R9 补验及归档已整理） |
| 上游契约 | [Spec 34](../../spec/34-camera-motion.md)、[Spec 50](../../spec/50-observed-camera-tracks.md)、[R8](style-opacity-authoring-r8.md)、[R9](style-fill-authoring-r9.md)。 |

## 1. 范围与请求

普通 Studio 工程中的已存在 `presentation.camera` 可创作四种数值 Camera Track。
Camera 不存在时不隐式创建。每个目标最多一轨，目标严格为
`{"camera":"presentation","property": property}`，property 为 `position.x`、
`position.y`、`rotation_degrees`、`scale` 之一。Camera Track 使用 `number`，
`linear` 或 Core 已有的 `ease-in-out`。普通创作不创建、替换、移除或改写来源型
Camera Track，不改变 Camera 基础 Transform，也不烘焙 Entity、Group 或构造状态。

`POST /api/action` 统一动作 `preview-edit-camera`，三个 operation 均复用既有
`DocumentEditorSession`、会话锁与普通 Proposal。必填公共字段为 `action`、
`revision`、`operation`，revision 为当前已接受完整 Revision ID。其余字段如下。

| operation | 必填 | 可选 | 接受的 Change |
| --- | --- | --- | --- |
| `create` | `property` | `value`、取样 `tick`、`interpolation` | `CreateCameraTransformTrackChange(track_id, property, ticks_per_second, interpolation)`，随后 `AddKeyframeChange(track_id, keyframe_id, 0, value)`。两项一个 Transaction。 |
| `add` | `track`、`tick`、`value` | 无 | 单项 `AddKeyframeChange(track_id, keyframe_id, tick, value)`。 |
| `edit` | `track`、`keyframe`、`tick`、`value` | 无 | 单项 `SetKeyframeValueChange(track_id, keyframe_id, value)`。 |

create 要求 Camera 存在且该属性尚无 Track。省略 value 时用该属性的基础 Camera
记录值（position 两个轴分别读取数组的对应元素）；省略 interpolation 为 `linear`。
显式 interpolation 只接受上述两种字符串。create 默认取样 tick 0，可在其它合法
tick 预览，首键仍固定写 tick 0。create/add/edit 均拒绝不在表内的额外字段，
包括客户端分配 Track/Keyframe ID、timebase、Camera target、元数据或 provenance。

add 要求空闲、非零 tick，允许中间插入及末键追加。即使新值等于该 tick 的采样值
仍可新增键。edit 以当前同轨 Keyframe ID 查找并校验原 tick 精确相等，允许改 tick 0。
add/edit 仅适用于普通 Camera 数值轨道，拒绝其它 Track 类型、来源型 Camera Track
及不合法 ID。三个 operation 的 value 必须为有限 JSON 数值，拒绝布尔、字符串、
null、非有限数和浮点转换溢出。scale 必须严格大于 0，规范化后同值改值返回 400。
旋转以记录的度数连续采样，沿用 Spec 34/32，不做角度折返或新插值。所有 tick 使用
Studio JSON 整数范围 `0..1_000_000`，add 使用 `1..1_000_000`。布尔、字符串、小数、
浮点形式及越界均拒绝。Track/Keyframe ID 是非空字符串并指向现存记录。
[Core 建轨及 Keyframe Change](../../svm/revisions.py) · [取样规则](../../svm/motion.py)

## 2. 文档版本、身份及取样

- create 复用 Document 已记录 timebase，即使当前无 Track，缺省时采用 24 ticks/s。
  `CreateCameraTransformTrackChange` 升级到 `svm-motion@0.6`，其它已有轨道仍需通过
  Core 完整验证。旧版本冲突返回 400，不隐式重写旧轨道。add/edit 保持原 timebase、
  版本、Track、目标、插值及其它键；edit 仅改变指定 keyframe.value。
- 新 Track ID 使用独立 `track:studio-camera-` 前缀，由 Document ID 及固定 target
  的规范化摘要确定。新 Keyframe ID 复用既有服务端 Track ID + 持久 tick 确定性生成器。
  在 Document 内的 Track ID、目标 Track 内的 Keyframe ID 分别按第一个可用的
  `-2`、`-3` 等后缀碰撞避让。Proposal/Transaction 的确定性身份绑定 base、operation、
  目标 Track、Keyframe、持久 tick、规范化 value 及 interpolation，取样 tick 和一次性
  会话令牌不影响持久身份。
- 数值规范化沿用 `canonical_motion_number` / `canonical_track_value`。原样记录值
  和每个相邻区间按已有 `linear` 或三次 smoothstep `ease-in-out` 取样，首尾键外钳制。
  混合 Group、Camera 和 Style Track 的所有动画保持原语义。Camera 运行时变换是
  `S(scale) × R(-rotation) × T(-position)`，不会重写其它记录。viewBox 是渲染输入。
  [Spec 32](../../spec/32-easing-interpolation.md) · [Spec 34](../../spec/34-camera-motion.md)

## 3. 请求与响应示例

使用 Demo 004 普通打开可在未建轨的 Camera position.x 上创建，基础值为 128。
Demo 003 已有四条 Camera Track，使用 `track:camera-position-x` 的空白 tick 36
补键及已有 `keyframe:camera-position-x-0042` 改值。三个独立例子如下，真实 ID 以
该 Document 的已接受 state 和服务器新建轨响应为准。

```json
{"action":"preview-edit-camera","operation":"create","revision":"revision:<head>","property":"position.x","tick":48}
```

```json
{"action":"preview-edit-camera","operation":"add","revision":"revision:<head>","track":"track:camera-position-x","tick":36,"value":0.03}
```

```json
{"action":"preview-edit-camera","operation":"edit","revision":"revision:<head>","track":"track:camera-position-x","keyframe":"keyframe:camera-position-x-0042","tick":42,"value":0.1}
```

响应沿用已接受 state，预览后顶层 `revision`、`document`、`svg`、`undo`、`redo`
和 `motionValues` 仍表达已接受状态，候选信息在 `preview` 中。add 的摘录如下。

```json
{
  "revision": "revision:<head>",
  "tick": 36,
  "document": {},
  "svg": "<accepted-final-svg>",
  "preview": {
    "id": "preview:studio:<token>",
    "kind": "camera-motion",
    "operation": "add",
    "camera": "presentation",
    "property": "position.x",
    "track": "track:camera-position-x",
    "keyframe": "keyframe:<server-generated-id>",
    "keyframe_tick": 36,
    "value": 0.03,
    "interpolation": "ease-in-out",
    "svg": "<candidate-svg>"
  }
}
```

create 的 candidate `keyframe_tick=0`、`value=128`、`interpolation="linear"`，取样
tick 48。edit 保持原 Keyframe ID、`keyframe_tick=42` 与 interpolation。三种预览
均返回 `kind="camera-motion"`，并在成功接受后返回新 Revision、`preview:null`。
[Demo 003](../../demo/003-camera-punch/scene.svm.json) · [Demo 004](../../demo/004-real-pop-animation/scene.svm.json)

## 4. 候选生命周期

复用 R8/R9 隔离候选和会话锁。真实 ProposalAcceptor.validate、候选独立 Runtime、
安全门禁与实际响应均准备成功后才发布候选。`GET /api/state` 改取样时重采样同一
候选，原令牌、写入 tick、value、Track/Keyframe ID 不变。与普通及锚定共用已有
活动编辑槽，仅成功准备的新候选替换旧候选。

```json
{"action":"accept-preview","revision":"revision:<head>","preview":"preview:studio:<token>","tick":72}
```

```json
{"action":"clear-preview","revision":"revision:<head>","preview":"preview:studio:<token>","tick":72}
```

确认与取消仅允许上列字段，tick 可省略（默认 0）。在锁内复核 head、base、当前
令牌与真实 Policy，确认重新校验安全门禁并准备响应后使用 ProposalAcceptor.accept
接受原 Proposal，确认取样 tick 不可改写编辑目标。每成功接受一次产生一个子 Revision，
create 的两项 Change 一起发布。取消仅清指定候选，无 Revision 写入。

每次成功预览签发新令牌。同一意图重新预览或同快照重新打开也不可复用旧令牌；
替换、确认、取消、历史导航、打开工程及成功改变 head 后旧令牌过期。并发确认最多
一个成功。Undo 回父 Revision、Redo 重回同一个子 Revision，接受新编辑清普通
Redo 路径但保留 DAG。失败验证、Policy、求值、渲染、投影或历史导航不得改变已接受
Revision、文档、DAG、Runtime、历史路径和原活动候选；解除故障后可原态重试。
[前轮统一生命周期](style-fill-authoring-r9.md#4-候选确认取消与历史)

## 5. Camera 数值安全与可渲染性

四通道 create/add/edit 共用同一个 Studio 安全门禁，在预览和确认准备阶段各执行
一次。按所有已记录 Keyframe 及基础值验证有效数值域，端点钳制与 Core exact
Fraction 插值无超调。安全判定覆盖所有时间区间及首尾保持，不依赖少数取样或仅当前
tick 的成功渲染。scale 全时域严格为正，四通道必须有有限的可计算取值与有限矩阵。
应保留 Core 的数值规范化、角度及插值语义，不修改 evaluator 或 SVG 数字语义。`Fraction` 精确插值不会因相反有限端点之间的浮点差值而溢出；不为旋转新增人为角度上限，已有极端有限度数 `1.7e308` 可计算弧度与三角函数。允许存储严格正的极小 scale，例如 `1e-13`，按既有 Scene 数值规则绝对值小于 `1e-12` 的系数可归零；有限 SVG 不附加强制可逆或任意最小 scale 要求。

复用 R6 `studio_scale` 的保守向上包络和有限运算，Camera 自身（即使没有 Group、
没有渲染实体）所有六个系数必须有限并覆盖 Scene/SVG 序列化的舍入。Camera 矩阵
`[C | c]` 中 `|Cij| <= s_max`，`c=-C*position`。分别覆盖两个轴乘法与加法的
可能溢出，旋转全部区间的弧度和三角函数域也须有限。已有全部 Group（含自身动画）
变换 `G=[A|b]` 应在同一门禁证明外层 `C*A` 与 `C*b+c` 有限，不能只验证某个
Group、首尾或当前 tick。采用保守系数上界，给运算与实际序列化留余量；变量异步
取峰值、乘法和求和均须纳入，无法证明则 fail closed 400。

Camera scale 直接创建、补键或改值还应复用 R5 `check_scale_envelope` 的全工程几何、
Group、Camera、stroke 和取景范围证明，满足 `_fit` 的宽高、padding、运算余量等
约束。对目前包络算法无法证明的新几何类别，安全拒绝并说明，验收用现有可证明的
真实场景或最小派生夹具验证，不新增几何语义。非 scale 采用 R6 仿射组合及重开证明，
避免把只针对 scale 的几何白名单扩展为普遍编辑限制，普通静态 CreatePath（含嵌套）
应有通过正例。

门禁额外实际求值 tick 0，执行与普通 open 同样的 `_opening_box`、FINAL 渲染，
再以当前 viewBox 准备确认/预览的实际取样与响应。显式 Camera matrix finite 检查
不能借由有无 Entity 绕过。遇极端有限数在当前 tick 能渲染却在另一区间矩阵、
移动或重开时溢出，应在接受之前拒绝，保留全部既有状态。合法常规数值照常创建、补键
和改值。具体中间时间反例使用普通空场景 identity Camera，已有 linear scale 键 `0:8e154, 100:1`，position.x 键 `0:0, 100:1`。在 tick 100 改 position.x 为 `8e154`，起止两帧均有限，但 tick 25/50/75 平移项可为负无穷，必须在预览及接受门禁拒绝；该用例直接验证空场景和区间内溢出。验收覆盖 Camera 本身位置与 scale 乘积、已有 Group 与新增 Camera 的合成
乘积/平移溢出、极端相反端点的插值区间、正常大但有限值和正 scale，拒绝非正 scale。
[已有 R5/R6 数值包络](../../svm/studio_scale.py) · [Scene 相机变换](../../svm/scene.py) · [Studio 正常开档](../../svm/studio.py)

## 6. 权限与来源保护

沿用 Studio 既有错误体 `{"error":"…"}` 和 Revision 冲突优先检查。公开 Schema、
Core Policy 词表与登记的 Change intents 各有边界，本轮保持三者现状。

| 已登记 intent | 普通 open | 运行时 403 验证 |
| --- | --- | --- |
| `("create_camera_transform_track", "presentation", property)` | Schema 接受此 action，但 Core deny 词表不含，且 Core known targets 没有 `presentation`。用 `targets:["*"]` 的 deny 证实 Core 400。 | 明确标记 Proposal Policy 注入拒绝夹具，先断言真实 intent。分别验证预览和接受，使用 wildcard 语义，确认无空 Track 或半写入。 |
| `("add_keyframe", track_id, keyframe_id)` | Core deny 词表支持，公开 Schema 不支持，普通 open 400。 | Core-valid deny，仅测试装载绕过 Schema，之后由真实 Policy 拒绝。建轨首键用 `targets:["*"]`，已有轨可用 Track ID。分别验证预览和接受。 |
| `("set_keyframe_value", track_id, keyframe_id)` | Schema 及 Core 均允许配置。用 `actor:"editor:studio"`、`effect:"deny"` 和已存在 Track ID 正常打开 200。 | 正常 HTTP 编辑，预览时真实 Policy 403；接受阶段可仅在准备阶段临时放行，再以真实 Policy 拒绝确认。 |

建轨的两条 intents 独立拒绝用例必须无部分写入。验证证据应如实区分 Schema/Core
定义拒绝、真实运行时 Policy、仅装载绕过 Schema 与 Policy 注入。

Spec 50 意义下 `ObservedCameraTrack` 来源型轨道不属于普通 Camera 创作。现有
公开 Schema 的 Track provenance 仍仅覆盖 `ObservedTranslationTrack`；合法 Core
的 Spec 50 ObservedCameraTrack 经普通 open 返回 400。将这一既有格式缺口独立跟踪，
本轮无需变更 Schema，也不允许先剥离 provenance 再打开。用实际 Spec 50 Core-valid
已验证来源夹具并仅在装载边界隔离 Schema 检查；普通 Camera add/edit 和旧直接改值
一律拒绝有来源的 Camera Track（400），保持真 provenance、所有四轨及其它 Document
记录。create 对已有同目标轨仍拒绝，不能覆盖来源型轨。保持 Spec 50 CREATE-only
Adapter 入口及 `VerifyObservedCameraTracksSourceChange` 的完整证据绑定。本轮没有
来源解除、替换、重新授权或在 Studio 引入源 Track 创作能力。

| HTTP | 条件 |
| --- | --- |
| 400 | 无效字段、类型、属性、插值或 value，目标缺 Camera、重复 Track/键、空闲 tick 0 补键、edit ID/tick 不符或同值、保护来源、无法证明安全、受控 Phase 1 调用新入口，确认/取消缺令牌或格式错误。 |
| 403 | 已进入真实 Proposal Policy 时拒绝，与 HTTP 信任边界拒绝分别记录。 |
| 409 | Revision 过期，候选 base 不同，或合法非空令牌已替换、取消、消费、过期或与活动候选不符。使用当前 Revision 重发旧令牌仍返回 409。 |

[ChangeAuthority](../../svm/change_authority.py) · [Core Policy](../../svm/policies.py) · [Schema](../../schema/svm-document-v0.1.schema.json) · [Spec 50](../../spec/50-observed-camera-tracks.md)

## 7. Studio UI、保存与旧入口

普通模式选择 Camera 或 Camera 的时间轴轨道。Camera Inspector 对未建轨的四种
属性提供建轨预览及插值选择，对已建普通轨显示当前真实采样，在空闲非零 tick 可补键，
在现存键（含 tick 0）可改值。源轨道只读，不提供普通写入控件。成功预览显示对应
候选，接受与取消遵循统一令牌协议，播放头切换无隐式写入。普通模式旧 `track-keyframe`
对 Camera 数值轨一律返回 400，提示使用新预览入口，避免直接接受绕过门禁。其它 Track
的既有 `track-keyframe` 行为、Group/Style、旧锚定和片段独立状态均保持。

Phase 1 实际受控视频对照拒绝新三种 operation 400，维持原允许的非 Camera legacy 数值改值、
旧锚定及受控来源校验；来源型 Camera Track 不得由旧改值修改。真实 Phase 1 上四条 Camera Track 均为 ObservedCameraTrack，旧 `track-keyframe` 对它们也必须拒绝且保持 provenance；普通 Schema 来源限制使用独立合法 S9C 产出复现，不用 Phase 1 的其他 Schema 不兼容记录替代。C R1-002 继续 DRAFT，
G1 与 Phase 1 D1 分开验收。任何受控路径不扩张普通编辑权限。

保存读取已接受 `state.document`，正式导出读取已接受当前 FINAL `state.svg`。
活动预览或取消期间两者只反映已接受记录，接受后才含新轨或值。普通 open 重开文件
在相同 tick、固定 viewBox 和渲染选项比较正式 SVG 字节及 Camera 外层 matrix，
验证 Track/Keyframe ID、插值、基础 Camera 与其它构造、Group、Style 不变。
[现有 Studio 前端](../../editor/studio/studio.js) · [Phase 1 兼容](style-fill-authoring-r9.md#6-studio-保存与兼容)

## 8. CAM1–CAM7 验收表

| ID | 验收项 | 通过条件 |
| --- | --- | --- |
| CAM1 | 四通道原子建轨 | Demo 004 position.x/y 正常 create，基础值默认、两种 interpolation、tick 48 预览与 tick 0 首帧。另用可证明派生夹具独立创建 rotation/scale，验证全部四属性、两项 Change 单一子 Revision、ID 碰撞、新旧 timebase 和旧语义升级、无 Camera、重复目标及非法字段 400。 |
| CAM2 | 四通道补键/改值 | Demo 003 四轨在空白非零 tick 补键并改已有键，包括 tick 0；播放头移开确认仍写原目标。检查 ID/tick、规范化同值、linear/ease-in-out 取样（两邻接区间及首尾钳制），重复 tick、非数值、错 ID/tick、其它类型 400。 |
| CAM3 | 全时间数值安全 | §5 正常合法数值、无 Group/无 Entity 场景、相反极值插值、极端有限 scale、位置乘积及 Camera×Group 系数/平移溢出，含当前取样成功但其它 tick 不可渲染的反例。分别覆盖预览和确认失败及重试；实际重开、静态 CreatePath 非 scale 正例、完整 scale 包络及固定 FINAL。 |
| CAM4 | 权限与来源 | §6 三层词表、真实运行时 Policy/注入分别按预览和确认验证、建轨两 intent 各单独拒绝。普通 open Spec50 来源记录 400 和隔离的合法来源保护、旧直接改值封闭、原 Spec50 Golden、旧权限模型回归。 |
| CAM5 | 状态生命周期 | 普通 HTTP 新令牌、替换、过期、取消、并发单次确认、同快照重开、Undo/Redo；R8/R9 与 Camera 双向候选替换；故障注入求值/渲染/投影、复验后原态可重试。 |
| CAM6 | 真实 Edge / 保存与导出 | 普通 Demo 004 position 建轨，Demo 003 补键与改值，时间轴定位、实际 Camera 外层矩阵，播放头移开确认、取消、Undo/Redo。预览期/取消后/接受后保存与正式导出、重开固定取景等价。Camera 基础值、其它记录不变，保持原 Demo 文件。 |
| CAM7 | 非回归及发布 | R1/R5/R6/R7/R8/R9（包括补验）、Core Motion、Golden、真实 Phase 1 旧路径与新入口拒绝；同候选四格 CI、浏览器与独立审查，候选报告、最终发布复验和各线证据绑定完整 SHA。 |

策划签收本文件的完整提交 SHA 后，实践与 CI 使用该确切契约。测试报告标明实际
checkout、环境及运行情况，所有同提交验收符合后才发布上游 main。修改生产代码
后重新组装候选并执行受影响门禁，审查报告与策划签收纳入发布版本。
