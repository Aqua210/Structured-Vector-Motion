# Group Motion Authoring Command Contract · R5-002

| 项目 | 记录 |
| --- | --- |
| 契约 | `group-motion-authoring@0.1` · 修订 R5-002 |
| 状态 | **DRAFT**，策划线签收本文件 SHA 前实践线不得实施。 |
| 基线 | `main` = `aae591d3b67c8dd8452e7305398a52b5e9a4d400` |
| R4 冻结 | `b7b08236b3998094fc101af336f9b0fd44076899`（[冻结 R1 契约](group-motion-authoring-r1-frozen.md)） |
| 起步 | PR #10 HEAD `0ab30d6503bf25fa083feb76c6b015acddc75c4c` |
| 关系 | 本修订**补充并收紧**冻结 R1，不推翻其建轨流程。R1 已覆盖且本文件未改写的语义仍以冻结 R1 为准。 |

## 0. 修订范围

本修订在冻结 R1 基础上新增或收紧以下方面，其余沿用 R1：

1. 权限模型：固定公开 Schema 与 Core 权限词表，明确 400 / 403 / 409 的边界。
2. Undo/Redo 的原子发布顺序。
3. Scale 的全区间校验（不得只校验当前 tick 或稀疏抽样）。
4. 移动（Group translate）的规范化轴去重与 Revision 粒度。
5. tick 0 首帧原子提交与普通 / 锚定 / 片段流程的兼容。

本文件不修改 Core、Studio、Schema、生产或测试代码，不新增 Change 类型、easing 曲线或
可动画通道。

## 1. 权限模型

### 1.1 保留现有 Schema 与 Core 权限词表

公开 [Schema](../../schema/svm-document-v0.1.schema.json) 的 `editPermission.actions`
枚举与 [Core 权限校验](../../svm/policies.py) 的允许动作词表**保持不变**。本修订不向
公开 Schema 增补 `create_group_transform_track` 或 `add_keyframe`。

事实（实施以当前代码为准，不得作为公开配置能力）：

- `add_keyframe` 出现在 Core 权限词表，但**不在**公开 Schema 枚举中。
- `create_group_transform_track` 仅作为 `CreateGroupTransformTrackChange` 的
  Change Authority intent 存在，**既不**在公开 Schema 枚举、**也不**在 Core 权限词表
  中。

### 1.2 普通 open 的 400

普通 `open` 载入一个在其 `edit_permissions` 中声明 `create_group_transform_track` 或
`add_keyframe` deny 的工程，分别因公开 Schema 枚举不包含该动作而**返回 400**，且
**活动工程保持不变**（失败的载入不替换当前已打开工程及其 head、Document、DAG、历史
和 pending）。

### 1.3 运行时 403 的独立验证

403 是运行时权限拒绝，不依赖公开工程配置。两条路径分别验证，且两类拒绝都必须保持
head、Document、DAG、历史和 pending 不变：

| 动作 | 403 验证方式 |
| --- | --- |
| `create_group_transform_track` | 通过已注册的 Change intent（`CreateGroupTransformTrackChange` → `("create_group_transform_track", group_id, property_name)`）配合 **Proposal Policy 注入夹具**注入 deny，使 `ProposalAcceptor` 拒绝该 Change。 |
| `add_keyframe` | 使用**Core 有效**、但**绕过公开 Schema** 的运行时快照（快照在 Core 语义下合法，但公开 Schema 因 `add_keyframe` 不在枚举而拒收），执行**真实 policy** 得到 403。 |

两条路径均验证：拒绝后无新增 Revision、无部分 Track、head 不变、历史 DAG 不变、
pending 不变。

### 1.4 不得声称的公开能力

本契约**不得**声称用户可经公开工程配置（`edit_permissions`）对
`create_group_transform_track` 或 `add_keyframe` 授权或拒绝。若后续确需该能力，必须
另立范围并经策划批准，至少覆盖：

1. Core / Schema 权限词表的增补；
2. Group 目标的语义；
3. 待分配 Track 的 target / 通配符规则；
4. 旧版读写兼容。

在此之前，这两项动作的 deny 只作为运行时 policy 验证存在，不作为面向用户的公开配置。

### 1.5 过期请求保持 409

过期 `head` 或过期 / 已消费 `preview` 一律返回 **409**（沿用冻结 R1），不因本修订的
400 / 403 边界而改变。

## 2. Undo/Redo 原子发布

Undo/Redo 必须**先准备后发布**，任何一步失败都保持全部状态不变，可正常重试。

```text
准备阶段（无副作用）
  1. 从目标 Revision 构建目标 Runtime。
  2. 用当前请求 tick 渲染该 Runtime，并组装完整响应。
发布阶段（一次提交）
  3. checkout 到目标 Revision。
  4. 更新历史（Undo/Redo 栈）与 pending。
```

约束：

- 准备阶段对 Store 的 head、历史、pending 无任何写入；渲染或响应组装失败时，当前
  head、Runtime、历史、pending 全部保持，客户端可原样重试。
- 发布阶段才改变 head、历史与 pending；成功后返回已接受状态的完整响应。
- 不得先 checkout 再渲染，否则渲染失败会留下半发布状态。

## 3. Scale 全区间校验

在 Studio **预览 / 接受之前**，Scale 的取值必须通过**全区间**校验。无法覆盖全部有效
tick、或无法正常保存并重开的范围，返回 **400** 且**保留状态**（head、Document、DAG、
历史、pending 不变）。

约束：

- 不得只校验当前取样 tick，也不得以少量抽样宣称支持全区间。
- 校验须覆盖轨道全部 Keyframe 所在区间及有效 tick 范围，并覆盖保存后重开同一快照的
  往返。
- 不得改变 Core 尺度语义：Core 仍只要求每个已记录 Keyframe 的 `scale > 0`，线性与
  `ease-in-out` 在正端点之间保持为正。本规则是 Studio 在预览 / 接受前的前置校验，不改
  `canonical_motion_number`、`_validate_sampled_target_value` 或插值语义。

### 3.1 复现

用 Demo 001 的 Signal Group 构造复现（实践线 `7e307` 的缺陷场景）：

```text
Signal Group origin = [3, 0]
移除原有 scale 轨道
rotation  tick 0 = 0°, tick ≥ 24 = 45°
```

`7e307` 在 tick 24 接受后，tick 0 与重开失败。修复后的判据：该范围在预览 / 接受前即
被 400 拒绝，且已接受状态与历史保持不变；任何能覆盖全部有效 tick 并能正常保存重开的
Scale 范围才允许进入预览与接受。

## 4. 移动（Group translate）轴去重

移动只提交**规范化比较后实际变化**的轴。

| 情形 | 行为 |
| --- | --- |
| 两轴均变化 | 双轴写入**同一个 Transaction、同一个 Revision**。 |
| 零轴变化 | 返回 **200**，且**不创建 Revision**。 |
| 单轴变化 | 仅提交该轴，返回 200。 |

约束：

- 比较使用规范化数值（`canonical_motion_number`），不做浮点近似等于；仅当规范化值确
  实不同才视为变化。
- 双轴变化不得拆成两个 Revision，必须一次原子提交。
- 零轴变化不产生 Revision，也不改变历史与 pending；当前预览保持可用。
- 移动不得绕过 tick 0 首帧原子提交或既有权限校验。

## 5. tick 0 首帧原子提交与兼容

- 保留冻结 R1 的 tick 0 首帧原子提交：`CreateGroupTransformTrackChange` 与
  `AddKeyframeChange(..., 0, value)` 始终在同一 Transaction、同一 Proposal 内共进共退。
- 与普通、锚定（`accept_anchored`）与视频片段（`accept-segment`）流程保持兼容：三者
  继续沿用各自既有来源与权限校验，本修订不改变其分发。
- 移动、Scale 校验与 Undo/Redo 原子发布不得破坏 tick 0 首帧的原子性与既有兼容路径。

## 6. HTTP 状态语义

| HTTP | 触发条件 |
| --- | --- |
| 200 | 预览通过、接受成功、取消成功；移动零轴（无变化）也返回 200 且不建 Revision。 |
| 400 | 参数缺失 / 类型错误；未知 Group / 通道 / 无 transform；重复目标；非法值或插值；对照模式建轨；普通 `open` 载入含 `create_group_transform_track` 或 `add_keyframe` deny 的工程；Scale 全区间校验不通过；候选验证失败。 |
| 403 | 运行时权限拒绝：`create_group_transform_track` 经 Change intent + Policy 注入夹具拒绝，或 `add_keyframe` 经 Core 有效快照的真实 policy 拒绝。 |
| 409 | `revision` 与 head 不符，或请求所指 `preview` 已替换 / 取消 / 消费 / 失效 / 与当前候选不符。 |

业务错误沿用 `{"error":"…"}`，客户端依赖状态码并刷新已接受状态。

## 7. 验收表

| 编号 | 验收项 | 通过判据 |
| --- | --- | --- |
| P1 | 保留 Schema 与 Core 权限词表 | 未向公开 Schema 增补 `create_group_transform_track` / `add_keyframe` |
| P2 | 普通 open 400 | 含两项 deny 的工程分别 400，活动工程不变 |
| P3 | create_group_transform_track 403 | Change intent + Policy 注入夹具拒绝；head/Document/DAG/历史/pending 不变 |
| P4 | add_keyframe 403 | Core 有效、绕过 Schema 的快照执行真实 policy；同上保持不变 |
| P5 | 不声称公开配置两项动作 | 契约与 UI 均不暴露两项 deny 的公开配置 |
| P6 | 过期请求 409 | 过期 head / preview 返回 409 |
| U1 | Undo/Redo 先准备后发布 | 渲染或响应失败时 head/历史/pending 全部不变，可重试 |
| U2 | Undo/Redo 发布原子 | checkout、历史、pending 一次生效 |
| S1 | Scale 全区间校验 | 无法覆盖有效 tick 或无法保存重开的范围预览/接受前 400，状态不变 |
| S2 | Scale 不稀疏抽样 | 校验覆盖全部有效 tick，而非当前 tick 或抽样 |
| S3 | 不改 Core 尺度语义 | Core scale > 0 与插值正性规则不变 |
| S4 | 复现 7e307 | origin=[3,0]、移除 scale、rotation 0°/45° 场景修复 |
| M1 | 移动轴去重 | 仅提交规范化比较后变化的轴 |
| M2 | 双轴一次 Revision | 两轴变化一个 Revision |
| M3 | 零轴 200 不建 Revision | 无变化返回 200 且无 Revision |
| T1 | tick 0 首帧原子 | 建轨 + 首帧同 Transaction |
| T2 | 普通/锚定/片段兼容 | 三流程继续各自校验，不受本修订破坏 |

## 8. 交接与门禁

- 本修订是 DRAFT，策划线签收本文件 SHA 后实践线方可实施。
- 实施与验收仍以冻结 R1 建轨流程为基础，本修订所列 P/U/S/M/T 各项为新增或收紧判据。
- 实施不得修改 Core、Studio、Schema、生产或测试；实现须保持确定性、闭世界 Change
  边界与实体身份不变量（见仓库根目录 `AGENTS.md`）。
