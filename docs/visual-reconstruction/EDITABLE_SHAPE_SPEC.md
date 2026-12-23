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
| Studio · Camera 建轨 | 在普通工程的已有相机上，选择尚无轨道的 `position.x`、`position.y`、`rotation_degrees` 或 `scale`。用 `preview-edit-camera` 的 `create` 预览。显式接受后，新轨道与 tick 0 首键在同一 Revision 生效。 | 不自动创建相机。预览时的播放头位置不改变首键时间。缩放必须为正，插值限 `linear` 和 `ease-in-out`。 |
| Studio · Camera 已有轨道 | 对普通、无来源记录的相机数值轨道，`add` 在空闲的非零 tick 补键，`edit` 按键 ID 和原 tick 改值。两者均用 `preview-edit-camera` 预览，`accept-preview` 接受，`clear-preview` 取消。 | 旧 `track-keyframe` 拒绝相机写入。带来源记录的相机轨道只读。[Spec 50](../../spec/50-observed-camera-tracks.md) 的观测证据建轨另有前置条件。 |
| Studio · Entity 样式 | 普通工程中，已有 Style 的 Entity 可用 `preview-edit-opacity` 或 `preview-edit-fill` 预览建轨、插键或改值，再显式接受。 | opacity 为受限数值，fill 使用离散颜色和 `hold`。每个 Entity 的每种属性最多一条目标轨道。 |
| Studio · 受控视频 | D1 对照仅允许修改符合条件的非相机数值键。Group 位移须先预览再确认。引导片段需选择受控对象并显式接受。帧证据不自动转换为身份或轨道。 | D1 禁用普通相机的建轨、补键和改值预览。四条 `ObservedCameraTrack` 均受保护，已有键也不能通过旧入口修改。 |
| `svm-motion-editor` / Motion Timeline | 对小型矩形/椭圆 Document 检查结构、已有 Track、多 Track、预览或提交编辑、checkout 父 Revision。存在数值 Operation Track/Keyframe 作者化和固定 anchored fixture 的兄弟 Proposal 分支。 | 使用自身兼容子集。Studio 的 SVG 导入、通用开放 Document 及引导视频流程属于 Studio 入口。 |

工作台代码与测试见 [svm/studio.py](../../svm/studio.py) · [editor/studio/studio.js](../../editor/studio/studio.js) · [tests/test_studio.py](../../tests/test_studio.py) · [svm/editor_motion.py](../../svm/editor_motion.py) · [svm/editor_server.py](../../svm/editor_server.py) · [tests/test_editor_motion.py](../../tests/test_editor_motion.py) · [tests/test_motion_authoring.py](../../tests/test_motion_authoring.py)。权威语义见 [spec/10-svg-import-adapter.md](../../spec/10-svg-import-adapter.md) · [spec/22-motion-revisions.md](../../spec/22-motion-revisions.md) · [spec/24-motion-authoring.md](../../spec/24-motion-authoring.md) · [spec/25-editor-anchored-regeneration.md](../../spec/25-editor-anchored-regeneration.md) · [spec/60-phase1-d1-freeze.md](../../spec/60-phase1-d1-freeze.md)。

## 复核入口

用 [Demo 001](../../demo/001-group-motion/scene.svm.json) 打开“对象组 3”，在空闲的 `translate.x` 上预览 `0.25`，确认前后分别观察时间轴，再撤销。可按 [README 操作说明](../../README.md#create-a-group-transform-track) 核对。

在普通工程打开 [Demo 004](../../demo/004-real-pop-animation/scene.svm.json)，选择相机，在 tick 48 预览一条空闲的 `position.x` 轨道。接受后检查首键落在 tick 0。在 tick 48 补一个值为 136 的键并接受，再将它改为 142 并接受。检查时间轴仍只有 tick 0 和 48 两个键。对照 D1 时，相机轨道不应出现这些写入入口。

- Group 建轨、插键、改值分别见 [tests/test_studio_group_motion_r5.py](../../tests/test_studio_group_motion_r5.py)、[tests/test_studio_group_keyframes_r6.py](../../tests/test_studio_group_keyframes_r6.py)、[tests/test_studio_group_keyframe_edit_r7.py](../../tests/test_studio_group_keyframe_edit_r7.py)。
- Camera 见 [Spec 34](../../spec/34-camera-motion.md)、[R10 创作契约](../technical/camera-motion-authoring-r10.md)和 [R10 HTTP 测试](../../tests/test_studio_camera_motion_r10.py)。CAM1/2 覆盖建轨与键编辑，CAM4/7 覆盖来源保护与受控视频限制。
- 样式范围见 [R8 opacity](../technical/style-opacity-authoring-r8.md)、[R9 fill](../technical/style-fill-authoring-r9.md) 和 [R9 签收记录](../planning/style-fill-r9.md)。回归入口为 [tests/test_studio_style_opacity_r8.py](../../tests/test_studio_style_opacity_r8.py) 和 [tests/test_studio_style_fill_r9.py](../../tests/test_studio_style_fill_r9.py)。
