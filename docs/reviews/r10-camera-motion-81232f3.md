# SVM R10 独立审查 · PASS

**审查对象 `81232f34263a6450422e8ca9b300e3ae5c2c5290`，CAM1–CAM7 通过，阻断清单为空。**
独立 checkout、正式浏览器回放、追加浏览器 DOM 回放与候选 Push CI 均绑定同一 SHA。

| 对象 | SHA |
| --- | --- |
| 实际审查 checkout | `81232f34263a6450422e8ca9b300e3ae5c2c5290` |
| 固定上游 main | `c7b765dab74e312d2ca271a5f540283bd409b6fc` |
| 五线共同基线 | `41d56a3fafcf3248d0b2e911b06d884e762dbbe5` |
| 冻结契约 §1–8 | `385be057edcab5bc58009fc304591a2aeea291e3` |
| 策划签收 | `996893e1bc28a3fe6c759e0cdef2b3aca755593c` |
| 实践 | `1603f17087372d363579ef138f370caf22627c91` |
| 独立测试 | `0a675e42ae6394bfb40009c96845362f635721b5` |

共同基线、契约、签收、实践、测试均核对为候选祖先，候选契约 blob 与冻结提交的 blob 一致。
共同基线距固定上游的差异仅 R9 三个补测文件和两份归档。候选的生产改动限于
`svm/editor_motion.py`、`svm/studio.py`、`svm/studio_scale.py`、`editor/studio/studio.js`。
Core Proposal、Revision、Motion、Policy、Scene、SVG Renderer、Schema、Spec、Demo、CI 工作流与共同基线一致。
候选 `git diff --check` 通过，独立工作树保持干净。
[冻结契约](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/385be057edcab5bc58009fc304591a2aeea291e3/docs/technical/camera-motion-authoring-r10.md) ·
[候选策划记录](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/81232f34263a6450422e8ca9b300e3ae5c2c5290/docs/planning/camera-motion-r10.md)

## CAM1–CAM7 独立复核

| 验收 | 结果 |
| --- | --- |
| CAM1 | 四通道 create 使用固定 target 和规范化值，服务端确定性身份、碰撞避让、timebase、原子 Track+tick 0 首帧与单子 Revision 均通过。Demo 004 的 position.x/y 可建轨；无 Camera、重复目标、版本冲突及非法字段原态拒绝。 |
| CAM2 | Demo 003 四轨非零 tick add、已有 tick edit、tick 0 与末键均通过。独立核对原身份、原插值、两邻接区间与首尾钳制，确认取样 tick 不改持久 tick。非法类型、同值、重复 tick、ID/tick 不符及非 Camera 目标拒绝。 |
| CAM3 | 四通道共用 Camera 自身与全部 Group 仿射包络，scale 额外 R5 全工程包络；预览、接受阶段各校验一次并实际准备正常重开 tick 0 与当前 FINAL。空场景内部溢出、组合系数、组合平移独立正反例通过。静态 CreatePath 和嵌套路径非 scale 正例，微小正 scale、极端有限旋转及相反端点保留 Core 语义。 |
| CAM4 | 三层权限证据如契约 §6，建轨与首键 intent 各有拒绝案例，无半写入。普通 Schema/Core 拒绝区别于运行时 403。独立真实 Spec 50 已验证 Camera 来源夹具，正常 open 对 provenance 拒绝；仅绕过 Schema 装载后，三个新 operation 与旧直接接口仍拒绝所有来源轨。 |
| CAM5 | 新预览单独 token、过期与取消、验证失败保留旧候选、显式确认锁、并发单次接受、Undo/Redo 及故障恢复通过。追加正常 HTTP Camera/R9 双向替换、四个不同 token、旧 token 确认和取消 409、缺 token 400、渲染故障后原 token 重试通过。 |
| CAM6 | 真实 Edge 的 Demo 004 建 position.x/y，Demo 003 补 position.x、改 position.y/rotation/scale。44 项操作，预览与取消后的保存和 FINAL 导出均仅含已接受值，接受后正式导出、Undo/Redo 及重开均通过。17 对固定取景 FINAL SVG 字节一致，外层 Camera 矩阵独立计算一致。第二次真实 Edge 追加 DOM 与前后展示对照。 |
| CAM7 | R5/R6/R7/R8/R9 及 R9 补验、Spec 34/50、Phase 1、Golden O、独立 Armor 及同 SHA CI 四格通过。真实 Phase 1 四条 ObservedCameraTrack 的 CRUD 入口维护来源保护，非 Camera 的既有受控数值修改与锚定路径仍通过。C R1-002 保持 DRAFT，G1 与 Phase 1 D1 独立。 |

## 独立追加复现

1. 空工作台的 Camera 设 scale linear 键 `0:8e154,100:1`，position.x linear 键
   `0:0,100:1`，尝试 tick 100 改为 `8e154`。Core 单独采样证实操作前后端点矩阵有限，
   修改后 tick 25/50/75 的平移为 `-inf`。正常 HTTP 预览返回 400。仅隔离 `_check_preview_safety`
   制造非法待确认候选后恢复真实检查，确认返回 400，head、全部历史 Document、DAG、Runtime、Redo、
   原活动候选和取样状态均保持。解除后可取消并接受合法 Camera 预览。该候选的 `_render` 独立
   检查 Camera 六项系数，不再依赖 Entity 存在。
2. 在 Spec 31 独立夹具中，以 Group.scale `0:8e154,100:1` 及 Camera.scale `0:1,100:1`
   构造 tick 100 的 Camera.scale 改 `8e154`，拒绝组合系数溢出。以 Camera.scale `1e154`、
   Group.translate.x `0:0,100:7e153`，改 Camera.position.x 的 tick 0 为 `-1.2e154`，拒绝组合平移溢出。
   两例预览和接受两门均拒绝并保持历史及候选原态。常规静态路径与嵌套路径的三种非 scale 创建、
   补键后，在各七个固定 tick 的 viewBox 与 FINAL SVG 重开字节一致。
3. Camera.scale `1e-13` 仍接受，旋转为 `1.7e308` 时 Core Scene 小系数归零，SVG matrix 有限。
   Camera.rotation 两端 `-1.7e308 → 1.7e308` 的线性插值中点为 0，七个时间点矩阵全有限。
   另用 large finite position.x 平滑插值，五个时间点矩阵全有限。没有人造旋转上限或额外最小 scale。
4. 使用 `ObservedCameraTracksAdapter` 及真实 Spec 50 `produce_compensated()` 已接受提案生成四条来源轨，
   将原始四轨和 timebase、基础 Camera 复制到 otherwise schema-valid 空工程，再验证 Core 合规。
   正常 Schema 报 `animation.content.3.provenance`（camera_target/property 未允许）。从此仅作为
   诊断的副本移除 provenance 后 Schema 通过，确认拒绝点；正式来源保护夹具完整保留 provenance。
   用仅装载边界的 Schema 隔离，逐条 normal create/add/edit 和旧 `track-keyframe` 均 400 且原态。
   另独立生成真实 Phase 1 bundle，四条受控 Camera 皆为 `ObservedCameraTrack`，逐条验证同样拒绝。
   基线预审中曾复现 Phase 1 旧直改可变更键值而保持原 provenance，现已封闭。
5. 在 Demo 002 工作副本和静态 Camera 中交替 R9 Fill add 与 Camera position.x create，确认四个独立
   token，同意图的持久身份一致；旧 token 确认或取消均 409、缺 token 400。故障注入 `_render`
   后原 token 可重试成功。合法候选替换及失败后引擎、历史和活动候选保持均经真实 HTTP 检查。
6. 在第二次实际 Edge replay，除原下载、保存、Undo/Redo 和重开判据，独立从
   `#artboard > svg > g` 读取原 `transform` 属性及浏览器 `SVGTransformList` 六个实际组件。
   44 组实际显示矩阵与服务器候选/已接受矩阵一致，12 个候选逐一点击查看修改前，再切回候选，
   DOM 矩阵相应变化。无页面错误，17 对 FINAL 重开再次一致。

## 可重复执行的证据

Windows Python 3.12.9、Node 24.24.0、Microsoft Edge 159.0.4402.72、Playwright Core 1.62.1。
全部本地证据绑定候选 checkout，外部临时探针及原始日志以 SHA-256 固定，临时材料未进入候选。

| 检查 | 结果 |
| --- | --- |
| `PYTHONPATH=tests python -m unittest -v test_studio_camera_motion_r10 test_camera_motion test_observed_camera_tracks test_studio_group_motion_r5 test_studio_group_keyframes_r6 test_studio_group_keyframe_edit_r7 test_studio_style_opacity_r8 test_studio_style_fill_r9 test_studio test_anchored_regeneration` | 121 项通过，含 16 项 R10 独立 HTTP；176.749 秒。日志 SHA-256 `ef82cb2e3d617c5d7cbcfd66bf9c759292ef74d927f55844261569e9d569f749`。 |
| 外部 `camera_probe.py` | 28 项通过，含 6 组额外探针及 unittest 自动发现的 22 项 R6；60.029 秒。脚本 SHA-256 `3bbaa2fbf94dabc9b0e14d22326ba243dd0e78e2fcc69243c78a1021b000abab`，日志 `09640d31379b1b78a12a3beb4bfbfdf57b0eddbf5aa1476d4e0c7d6a04993622`。 |
| `python -m unittest -v research.studio-motion-reconstruction.test_armor_validation` | 7 项通过。 |
| Ruff format/check、Pyright、JS 语法检查 | 全部通过。初次不指定解释器的 Pyright 因本机默认 Python 路径不能解析依赖；显式选择运行本地测试的 Python 路径后 0 errors/0 warnings。未改变仓库配置。 |
| `node tests/studio_camera_motion_r10_edge.cjs`（绑定 `SVM_R10_EXPECT_SHA`） | PASS，44 操作、17 固定样本、0 浏览器错误，报告 SHA-256 `ccdc7102766d617019ac1b04fca67105c2e3d360c859a46a684f6a7b5c199996`。 |
| 外部 `camera_dom_probe.cjs`（在同候选 Edge replay 追加 DOM 测量） | PASS，44 组真实 DOM、12 个展示切换、17 对固定 FINAL 样本。脚本 SHA-256 `5f22bda8b695ee39730b54daeb02debfa2405fb7ee47073393c04acdca299bea`，报告 `453f08e9fa7cbaf7c7e3715af89316178ac66bbb4c7f9c6fbe798a102a9ed5de`。 |

## 同候选四格 Actions

[候选 Push CI](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50831561946) 已完成，四格均 PASS。逐个作业读取实际日志，`git log -1 --format=%H` 输出均为 `81232f34263a6450422e8ca9b300e3ae5c2c5290`，每格 643 项全套 unittest 及 7 项 Armor 通过。

| 平台 | Python | unittest / Armor | 作业 |
| --- | --- | --- | --- |
| Ubuntu | 3.11 | 643 + 7，503.794s / 0.699s | [156879847642](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50831561946/job/156879847642) |
| Ubuntu | 3.12 | 643 + 7，767.996s / 1.104s | [156879847286](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50831561946/job/156879847286) |
| Windows | 3.11 | 643 + 7，794.307s / 1.071s | [156879847321](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50831561946/job/156879847321) |
| Windows | 3.12 | 643 + 7，648.432s / 1.013s | [156879846577](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50831561946/job/156879846577) |

本报告仅为上述完成全部门禁的固定候选签收。后续如果生产或测试代码变动，需要重新绑定候选并验收。
