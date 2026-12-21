# DOC-05 · 可编辑形状

SVM-DOC-001 · 专题草案。编辑入口按当前实际可调用的 UI 和受支持的接受流程说明。

## 定义与变更边界

| 概念 | 作用 |
| --- | --- |
| Path | 构造定义中的路径数据（如 `CreatePath.d`）。闭合填充路线用显式 `PathToPolygon` 计算区域。 |
| Primitive | 带注册类型和参数的图元，例如 Rectangle 或 Ellipse。可编辑参数由定义和消费者的入口共同约束。 |
| Entity | 稳定的对象标识，绑定构造输出提供几何，Style 和 Render Stack 提供呈现。结构拆分创建新语义 Entity ID，普通求值和受支持的参数编辑保持身份。 |
| Operation | Construction Program 的已注册计算节点。执行遵循签名、输入和返回的不可变 Value；几何 Value ID 随内容变化。 |
| Group | 显式成员集合。Group Transform 可在固定 origin 外组合成员变换。成员几何独立记录。 |
| Layer Candidate | 某种来源的候选覆盖、边界或层关联。证据的接受、Group 提升和呈现排序各自具备授权。 |
| Render Stack | 已接受呈现的绘制顺序。与 DAG、来源提取顺序和语义父子分别记录。 |
| Proposal / Revision | 用户或适配器提出变更。预览对确切 base Revision 验证，接受经注册 Change、权限和原子 Transaction 后得到新 Revision。 |
| Undo | 编辑会话可 checkout 父 Revision，Studio 的 redo 记录同一会话中可前进的状态。Revision Graph 和 UI 导航状态各自持有。保存的 Document 保留构造和作者化意图，跨会话历史按独立 Revision 存储契约处理。 |

依据 [spec/00-svm-core-model.md](../../spec/00-svm-core-model.md) · [spec/01-invariants.md](../../spec/01-invariants.md) · [spec/02-document-format-v0.1.md](../../spec/02-document-format-v0.1.md) · [spec/03-adapter-proposal-boundary.md](../../spec/03-adapter-proposal-boundary.md) · [spec/05-system-boundaries.md](../../spec/05-system-boundaries.md) · [spec/06-operation-registry.md](../../spec/06-operation-registry.md) · [spec/30-group-transform.md](../../spec/30-group-transform.md) · [tests/test_golden_b.py](../../tests/test_golden_b.py)。

## 当前用户入口

| 入口 | 已有行为 | 限制 |
| --- | --- | --- |
| Studio 普通画布 | 新建矩形/椭圆并设初始填色；受支持的 (x,y) 或 (cx,cy) 可拖拽；可改 Operation 有限数值。满足注册目标要求的 Operation 属性可原子创建 Track/初始 Keyframe 或添加、修改当前 tick 的 Keyframe。支持受限 SVG 导入、原生 Document 保存与重开、当前帧 SVG 导出和会话 undo/redo。 | 没有通用 Bézier 节点编辑、任意布尔工具、自动 Layer Candidate 转呈现、拖拽重排 Render Stack 或通用前背景分割入口。导入路径可显示和保存，`d` 为字符串，数值 Inspector 不提供曲线控制点编辑。 |
| Studio · Group Inspector | 在普通工程选择已有 Transform 的 Group。空闲的 `translate.x`、`translate.y`、`rotation_degrees`、`scale` 可用 `preview-create-group-track` 预览建轨。接受后 Track 与 tick 0 的首键在同一 Revision 生效。 | 通道已占用时不能重复建轨。缩放必须为正。预览期间保存和导出仍使用已接受的 Document。 |
| Studio · Group 已有轨道 | 对支持的数值轨道，空闲的非零 tick 可用 `preview-add-group-keyframe` 插键，已有键用 `preview-edit-group-keyframe` 改值。`accept-preview` 接受，`clear-preview` 放弃。 | 改值保留原键的 tick 和身份。插键和建轨是不同操作。仅查看采样值不会写入。 |
| Studio · Camera Inspector | 从图层列表选择已有相机。已有数值键所在的 tick 可以用 `track-keyframe` 改值，键间显示只读采样值。 | 此入口没有创建 Camera Track 或在空 tick 插键的操作。[Spec 50](../../spec/50-observed-camera-tracks.md) 的观测证据建轨另有前置条件。 |
| Studio · Entity 样式 | 普通工程中，已有 Style 的 Entity 可用 `preview-edit-opacity` 或 `preview-edit-fill` 预览建轨、插键或改值，再显式接受。 | opacity 为受限数值，fill 使用离散颜色和 `hold`。每个 Entity 的每种属性最多一条目标轨道。 |
| Studio · 受控视频 | D1 对照可改已有数值键。Group 位移必须先预览再确认。引导片段需选择受控对象并显式接受。 | D1 对照不开放普通工程的建轨流程。帧证据不自动转换为身份或轨道。 |
| `svm-motion-editor` / Motion Timeline | 对小型矩形/椭圆 Document 检查结构、已有 Track、多 Track、预览或提交编辑、checkout 父 Revision。存在数值 Operation Track/Keyframe 作者化和固定 anchored fixture 的兄弟 Proposal 分支。 | 使用自身兼容子集。Studio 的 SVG 导入、通用开放 Document 及引导视频流程属于 Studio 入口。 |

工作台代码与测试见 [svm/studio.py](../../svm/studio.py) · [editor/studio/studio.js](../../editor/studio/studio.js) · [tests/test_studio.py](../../tests/test_studio.py) · [svm/editor_motion.py](../../svm/editor_motion.py) · [svm/editor_server.py](../../svm/editor_server.py) · [tests/test_editor_motion.py](../../tests/test_editor_motion.py) · [tests/test_motion_authoring.py](../../tests/test_motion_authoring.py)。权威语义见 [spec/10-svg-import-adapter.md](../../spec/10-svg-import-adapter.md) · [spec/22-motion-revisions.md](../../spec/22-motion-revisions.md) · [spec/24-motion-authoring.md](../../spec/24-motion-authoring.md) · [spec/25-editor-anchored-regeneration.md](../../spec/25-editor-anchored-regeneration.md) · [spec/60-phase1-d1-freeze.md](../../spec/60-phase1-d1-freeze.md)。

## 复核入口

用 [Demo 001](../../demo/001-group-motion/scene.svm.json) 打开“对象组 3”，在空闲的 `translate.x` 上预览 `0.25`，确认前后分别观察时间轴，再撤销。可按 [README 操作说明](../../README.md#create-a-group-transform-track) 核对。Camera 的只读判断见 `renderMotionInspector` 和 `Studio.action` 下游的 `track-keyframe` 处理。

- Group 建轨、插键、改值分别见 [tests/test_studio_group_motion_r5.py](../../tests/test_studio_group_motion_r5.py)、[tests/test_studio_group_keyframes_r6.py](../../tests/test_studio_group_keyframes_r6.py)、[tests/test_studio_group_keyframe_edit_r7.py](../../tests/test_studio_group_keyframe_edit_r7.py)。
- 样式范围见 [R8 opacity](../technical/style-opacity-authoring-r8.md)、[R9 fill](../technical/style-fill-authoring-r9.md) 和 [R9 签收记录](../planning/style-fill-r9.md)。回归入口为 [tests/test_studio_style_opacity_r8.py](../../tests/test_studio_style_opacity_r8.py) 和 [tests/test_studio_style_fill_r9.py](../../tests/test_studio_style_fill_r9.py)。
