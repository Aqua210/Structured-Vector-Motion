# SVM R10 · Studio Camera Motion 创作策划

状态：候选 CAM1–CAM7 已通过，发布前复验中。

## 共同基线与 R9 收口

| 对象 | 完整 SHA / 证据 |
| --- | --- |
| 正式上游 main | `c7b765dab74e312d2ca271a5f540283bd409b6fc` |
| R9 补充测试 | `b2712cfe527ad81cf57d457cb2da138ad980070e` · [CI #330](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50733021296) |
| R9 策划归档 | `96a88c63ed365a8a0b1946fe245295ac1c330eae` |
| R9 审查归档 | `2187caf4706b93d1c1af07df31226427e6890f8d` |
| 五线共同派工基线 | `41d56a3fafcf3248d0b2e911b06d884e762dbbe5`（已发布集成分支） |

三项成果依次保留原提交，通过普通 merge 汇入从固定 main 创建的集成分支。
固定 main 到共同基线的差异核对为：

- `tests/studio_style_fill_r9.md`、`tests/studio_style_fill_r9_edge.cjs`、`tests/test_studio_style_fill_r9.py`
- `docs/planning/style-fill-r9.md`、`docs/reviews/r9-style-fill-bb00463.md`

没有生产代码差异。CI #330 四格逐一核对实际 checkout 均为补测 SHA，
每格 627 项 unittest 加 7 项 Armor 通过。共同基线本机独立复跑 16 项 HTTP、
真实 Edge 44 项操作、18 对固定 viewBox FINAL SVG 样本保存重开逐字节一致，
浏览器错误为零。工作树干净，`git diff --check` 通过。

## 范围和依赖

- [Spec 34](../../spec/34-camera-motion.md) 的 Camera position.x/y、rotation_degrees、
  scale，以及 linear/ease-in-out、外层 world-to-view 仿射。保留已有静态 Camera。
- [Spec 50](../../spec/50-observed-camera-tracks.md) 的来源绑定四轨。普通作者入口须
  保护可信 ObservedCameraTrack，保留已发布受控来源工作流。
- 依 [R8](../technical/style-opacity-authoring-r8.md) 和 [R9](../technical/style-fill-authoring-r9.md)
  普通 Proposal、独立 Runtime、一个活动预览、显式接受的既有架构。单个
  DocumentEditorSession，Core Change Authority、Revision 与 Motion 路径复用。
- 以 [Demo 003](../../demo/003-camera-punch/) 及其确定性派生夹具覆盖四通道。
  保留 Demo 001–004、R5 Scale 门禁、R6/R7 Group、R8/R9 Style。
- [Studio 数值安全](../../svm/studio_scale.py) 的 R5 全场景和 R6 仿射证明为现有依赖。
  Camera 作用于全场景，必须同时考虑位置、旋转、正 scale、平移系数与 Group 组合。
- A、B、C 独立验收。C R1-002 继续 DRAFT，G1、Phase 1 D1 各自门禁。
  Motion 第一优先级。关键帧移动删除与新增插值安排后续。

## 五线与交付

| 职责 | 分支 | 门禁 |
| --- | --- | --- |
| ① 策划与集成 | `agent/planning-r10-camera-motion`、`codex/r10-camera-motion-integration` | 契约签收、候选 SHA、最终发布 |
| ② 文档 | `agent/docs-r10-camera-motion-contract` | Camera 命令、来源与数值安全契约 |
| ③ 实践 | `codex/r10-camera-motion` | Studio HTTP、Session、Inspector 及安全实现 |
| ④ 独立 CI | `codex/r10-camera-motion-tests` | 独立 HTTP、真实 Edge、四格 checkout |
| ⑤ 独立审查 | `agent/review-r10-camera-motion` | 只读预审及同候选独立报告 |

## CAM1–CAM7 验收

| 编号 | 验收 |
| --- | --- |
| CAM1 | 四通道建轨及 tick 0 首帧原子，默认基础 Camera 值，合法插值与 timebase，Camera v0.6，稳定 ID |
| CAM2 | 非零空 tick 补键、已有键改值含 tick 0，端点/中间插值和末键保持，原 Track/Keyframe/tick/其它通道一致 |
| CAM3 | Camera 与全部相关 Group 的全时间渲染安全，非正或溢出 scale、位置/旋转及组合溢出拒绝，普通重开、真实正例 |
| CAM4 | 请求和真实 Policy，Schema 与 Core-only、注入拒绝分离，ObservedCameraTrack 来源及旧路由兼容 |
| CAM5 | 候选置换、显式接受/取消、过期、并发、失败原态重试、Undo/Redo |
| CAM6 | Edge 四通道实际操作，播放头移动后接受，活动预览保存与 FINAL 导出、重开固定取景字节等价 |
| CAM7 | Group、Opacity、Fill、Phase 1、旧数值路由与 Golden 回归，独立 C 门禁保留 |

## SHA 台账

| 项目 | 证据 |
| --- | --- |
| 冻结契约 | `385be057edcab5bc58009fc304591a2aeea291e3` §1–8 · [契约](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/385be057edcab5bc58009fc304591a2aeea291e3/docs/technical/camera-motion-authoring-r10.md) |
| 实践 | `1603f17087372d363579ef138f370caf22627c91` |
| 独立测试 | `0a675e42ae6394bfb40009c96845362f635721b5` |
| 整合候选 | `81232f34263a6450422e8ca9b300e3ae5c2c5290` · [候选四格 CI](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50831561946) |
| 独立审查 | `64a062715cd0af774045a029754a5c6765dc36e4` · [PASS 报告](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/64a062715cd0af774045a029754a5c6765dc36e4/docs/reviews/r10-camera-motion-81232f3.md) |
| 上游发布 | 待最终本地复验与 main CI · [最终记录](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/agent/planning-r10-camera-motion/docs/planning/camera-motion-r10.md) |

## 集成与发布

签收完整冻结契约后，实践与独立 CI 同步开发；在同一候选 SHA 运行四格
Windows/Ubuntu × Python 3.11/3.12、真实 Edge 和独立审查。生产返工形成新候选，
重新运行受影响门禁。候选通过后在刷新且干净的本地 main 汇入候选、独立审查报告及
策划签收，核对候选至发布版本差异仅为这些文档，完成最终全量检查和正常非强制直推。
核对远端 SHA、四格实际 checkout 与 CI 结论后标记 RELEASED，保留全部分支。

## 流程观察（持续记录）

R9 三项补充证据已一次性纳入共同基线。原会话交接接口返回参数错误，改由独立代理执行
文档、预审与测试准备，实践在契约签收后开始，避免再次等待历史成果。


## 契约签收与独立预审

策划正式签收文档提交 `385be057edcab5bc58009fc304591a2aeea291e3` §1–8，
以精确 SHA 为准，其内 DRAFT 保留历史起草记录。统一 `preview-edit-camera`、
operation=create/add/edit、kind=camera-motion 及显式确认取消。普通旧 `track-keyframe`
对 Camera 返回 400，引导新预览。其它旧数值入口保留。真实 Phase 1 的四条 Camera 都为
ObservedCameraTrack，直接旧改值会保留失真 provenance，R10 阻断该入口。Phase 1
非 Camera 既有数值与锚定行为保持。

预审实证普通空场景含两条 linear Camera 轨，scale [0:8e154,100:1]、position.x
[0:0,100:1]，tick 100 改 position.x 为 8e154 时当前和端点有限，但内部 tick
25/50/75 平移项为负无穷。四通道共用 preview/accept 的 Camera 六系数、所有 Group
组合、当前 FINAL 与普通重开门禁。直接 scale 另走 R5 全工程包络；其它通道保持 R6
路径适用性。Core 的极小正 scale、角度、Fraction 插值语义不另设阈值。

权限遵循契约 §6 三层证据。create_camera_transform_track 公开 Schema 支持、Core
Policy 定义拒绝（400），运行时使用真实 intent 注入拒绝（403）。add_keyframe
Core-only，set_keyframe_value 双层可配置。独立跟踪 Schema 对合法 Spec 50
ObservedCameraTrack provenance 的普通 open 400（现有格式缺口）；后续若扩充
Schema 需单独批准、兼容性验收和来源规则，不扩大本轮 Core 与格式范围。

## 首候选交付

实践 `1603f17087372d363579ef138f370caf22627c91` 限四个 Studio 生产文件，
独立测试 `0a675e42ae6394bfb40009c96845362f635721b5` 为四个测试/复现文件。
两者共同基线一致。实践分支临时整合通过独立 HTTP 16 项、Edge 44 项界面操作和
17 份重开样本、Group 93 项、R9 16 项和 Studio 7 项回归及静态检查。
整合候选 `81232f34263a6450422e8ca9b300e3ae5c2c5290` 同时包含两者、冻结契约
及策划签收；Core、Schema、Spec、Demo、CI 配置与共同基线完全一致。候选 SHA
已同步交 CI 和审查。独立 CI 先完成同候选 HTTP 16/16、Edge 44 项操作和 17 对
固定取景 FINAL SVG 重开逐字节一致，无浏览器错误。完整门禁继续等待。

## 候选门禁正式签收

共同基线的额外 [四格 CI](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50829272319)
实测 checkout 全部为 `41d56a3fafcf3248d0b2e911b06d884e762dbbe5`，每格 627+7。

首候选无需生产返工。独立 CI 16 项 HTTP 与真实 Edge 44 次操作、17 对固定 FINAL
重开全部通过；同候选四格 Actions 每格实际 checkout `81232f34263a6450422e8ca9b300e3ae5c2c5290`，
643 项 unittest、7 项 Armor，全部成功。[候选四格](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50831561946)

独立审查报告 `64a062715cd0af774045a029754a5c6765dc36e4` 唯一父提交为同候选，
CAM1–CAM7 PASS，无阻断。121 项专项、28 项补验、7 项 Armor 及两套 Edge 通过；
独立追加 44 组真实 SVG DOM 矩阵、12 个前后展示切换、17 对重开样本全部一致。
策划正式签收以上证据。在刷新并核对上游 SHA 后，干净本地 main 汇入候选、审查报告
与策划签收，确认相较候选仅两份文档差异，执行最终全量、静态、CLI、真实 Edge 复验。

后续发布 SHA、main CI 与流程复盘登记于策划分支的最终记录。
