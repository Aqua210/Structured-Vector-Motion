# SVM-DOC-001 · 仓库文档一致性报告

2026-12-23 · A 域专题参考草案。先读[能力矩阵](VISUAL_RECONSTRUCTION_CAPABILITY_MATRIX.md)了解可用范围，再按[可编辑形状](EDITABLE_SHAPE_SPEC.md)核对操作入口。公共交接尚待决策的内容列在[接口缺口](INTERFACE_GAP_REPORT.md)。

## 版本与适用范围

| 阶段 | 依据 | 可以得出的结论 |
| --- | --- | --- |
| 2026-12-02 历史调查 | DOC-001 `7c1cde9`、[DOC-002 矩阵](../program/CAPABILITY_BASELINE_MATRIX.md) `aae591d` | 仅说明当时的调查，工作区状态不外推。 |
| PR #20 原始版本 | 基线 `51dabfdcded91570ebb1321e0c653d48cffa037a`，提交 `2614266c369584167d348235f73a101bc7870692` | 原始差异仅含本目录八份文档。原先的 Group 建轨说明与主线不符。 |
| R3 历史实测 | 主线 `c7b765dab74e312d2ca271a5f540283bd409b6fc`，文档 `57df2273c6db2ecd35789531a44b4d2ccfe41a89` | 当时 D1 相机 position.x 在 tick 11 无键时拒绝改值，在 tick 12 已有键时允许改值。R10 已改变此行为。 |
| R4 本次复核 | 主线 `489ef913b286d60b162ee613c1009a7db6f2c7d2`，同步后的文档基线 `c0d653bfeecee38be2eaf8d81e5f71ca6b2a9ecf` | 下文按 R10 复核普通工程与 D1 的相机写入权限。最终文档提交和 CI 结果见 PR #20。 |

DOC-001 由文档线维护，各领域核对实现，仓库维护者审查接收。文件名中的 SPEC 表示专题说明。DOC-002 的 [A 域总览](../program/DOMAIN_A_VISUAL_STRUCTURE.md)、[跨域契约](../program/CROSS_DOMAIN_INTERFACE_CONTRACT.md)与[门禁草案](../program/SVM_QUALITY_GATES.md)由策划线组织评审。依[现行规则](../../AGENTS.md#program-scope-and-priorities)，路线图须经策划负责人明确批准后才生效。此前沿用已冻结规范与已批准的验收条件。正式 Schema 约束通用文件校验，测试说明实际行为。两者冲突时记录差异，交维护者与策划负责人处理，专题文档无权修改门槛。

## DOC-01 · Sources of truth

对照原 PR 和当前主线的 [Sources of truth](../../AGENTS.md#sources-of-truth)，逐项核对 45 条路径。其中 43 项指向 Spec 00、01、05–44（编号 25 有两份），另两项为示例和测试。`spec/` 共 64 份 Markdown。未列入这段索引的 21 份为 [02](../../spec/02-document-format-v0.1.md)、[03](../../spec/03-adapter-proposal-boundary.md)、[04](../../spec/04-invariant-coverage.md) 和 45–62。索引只描述入口，约束范围取决于各规范自身的状态与适用对象。例如 Spec 04 直接引用 Spec 52 的固定原点组合与原子接受覆盖。下表给出查阅入口，测试链接本身不代表本次执行。

| Spec | 内容 | 在仓库 | 列于 Sources of truth | 可执行依据 |
| --- | --- | --- | --- | --- |
| [spec/45-svg-geometry-observations.md](../../spec/45-svg-geometry-observations.md) | 非对称 SVG 几何地标 | 是 | 否 | [tests/test_svg_geometry_observations.py](../../tests/test_svg_geometry_observations.py) |
| [spec/46-verified-observed-rotation-tracks.md](../../spec/46-verified-observed-rotation-tracks.md) | 旋转 Track 创建 | 是 | 否 | [tests/test_observed_rotation_tracks.py](../../tests/test_observed_rotation_tracks.py) |
| [spec/47-observed-rotation-track-reauthoring.md](../../spec/47-observed-rotation-track-reauthoring.md) | 旋转 Track 显式重写 | 是 | 否 | [tests/test_observed_rotation_tracks.py](../../tests/test_observed_rotation_tracks.py) |
| [spec/48-synthetic-motion-recovery.md](../../spec/48-synthetic-motion-recovery.md) | 合成运动恢复 | 是 | 否 | [tests/test_synthetic_motion_recovery.py](../../tests/test_synthetic_motion_recovery.py) |
| [spec/49-synthetic-camera-compensation.md](../../spec/49-synthetic-camera-compensation.md) | 合成相机补偿 | 是 | 否 | [tests/test_synthetic_camera_compensation.py](../../tests/test_synthetic_camera_compensation.py) |
| [spec/50-observed-camera-tracks.md](../../spec/50-observed-camera-tracks.md) | 已验证 Camera Track 作者化 | 是 | 否 | [tests/test_observed_camera_tracks.py](../../tests/test_observed_camera_tracks.py) |
| [spec/51-shared-camera-multi-object-recovery.md](../../spec/51-shared-camera-multi-object-recovery.md) | 共享相机多目标恢复 | 是 | 否 | [tests/test_shared_camera_multi_object_recovery.py](../../tests/test_shared_camera_multi_object_recovery.py) |
| [spec/52-geometry-correct-translation-authoring.md](../../spec/52-geometry-correct-translation-authoring.md) | 固定枢轴下正确的 Group 位移 | 是 | 否 | [tests/test_geometry_correct_translation.py](../../tests/test_geometry_correct_translation.py) |
| [spec/53-repeated-frame-observation-occurrences.md](../../spec/53-repeated-frame-observation-occurrences.md) | 重复帧 occurrence 身份，SVG 生产者规范 | 是 | 否 | [tests/test_repeated_frame_occurrences.py](../../tests/test_repeated_frame_occurrences.py) |
| [spec/54-multi-anchor-camera-consensus.md](../../spec/54-multi-anchor-camera-consensus.md) | 多锚点相机共识，证据扩展规范 | 是 | 否 | [tests/test_camera_consensus.py](../../tests/test_camera_consensus.py) |
| [spec/55-conservative-sparse-observations.md](../../spec/55-conservative-sparse-observations.md) | 显式单缺口，受限恢复规范 | 是 | 否 | [tests/test_sparse_observation_recovery.py](../../tests/test_sparse_observation_recovery.py) |
| [spec/56-controlled-raster-observations.md](../../spec/56-controlled-raster-observations.md) | 受控光栅观测，输入契约 | 是 | 否 | [tests/test_raster_geometry_observations.py](../../tests/test_raster_geometry_observations.py) |
| [spec/57-controlled-raster-camera-recovery.md](../../spec/57-controlled-raster-camera-recovery.md) | 受控光栅相机恢复，实测证据扩展 | 是 | 否 | [tests/test_raster_camera_recovery.py](../../tests/test_raster_camera_recovery.py) |
| [spec/58-explicit-multi-object-raster-recovery.md](../../spec/58-explicit-multi-object-raster-recovery.md) | 多对象光栅恢复，集成验收契约 | 是 | 否 | [tests/test_multi_object_raster_recovery.py](../../tests/test_multi_object_raster_recovery.py) |
| [spec/59-deterministic-video-frame-ingestion.md](../../spec/59-deterministic-video-frame-ingestion.md) | 视频摄取，受限输入与证据契约 | 是 | 否 | [tests/test_video_ingestion.py](../../tests/test_video_ingestion.py) |
| [spec/60-phase1-d1-freeze.md](../../spec/60-phase1-d1-freeze.md) | 阶段一 D1 冻结记录 | 是 | 否 | [tests/test_phase1_demo.py](../../tests/test_phase1_demo.py) |
| [spec/61-r2-multi-gap-sparse-evidence.md](../../spec/61-r2-multi-gap-sparse-evidence.md) | 配置缺口数量的多间隔证据规范 | 是 | 否 | [tests/test_multi_gap_sparse_evidence.py](../../tests/test_multi_gap_sparse_evidence.py) |
| [spec/62-keyframe-candidate-inference.md](../../spec/62-keyframe-candidate-inference.md) | 关键帧候选推断，仅证据规范 | 是 | 否 | [tests/test_keyframe_candidate_inference.py](../../tests/test_keyframe_candidate_inference.py) |

建议只增设三个分组入口，分别导向 45–52 的运动作者化、53–60 的观测与受控视频、61–62 的稀疏证据与关键帧推断。保留[历史路线](../../AGENTS.md#existing-core-roadmap)中的 v0.2 记录。当前重追踪按 [Spec 15](../../spec/15-entity-reconciliation.md#matching-v03) 和 [匹配实现](../../svm/adapters/bitmap_reconcile.py) 使用 `svm-multifeature-greedy@0.3`。本次未改动治理文件。

## README 与当前入口

| 检查项 | 核对结果 | 建议文档修订 |
| --- | --- | --- |
| Editor | Studio、导入 SVG、矩形/椭圆拖拽、数值/关键帧、原生保存和 SVG 当前帧导出有实现。开发章节结尾称项目 “not yet an editor”，与本页开头及 Studio 测试冲突。旧 Motion Editor 与 Studio 是不同入口。[README.md#svm-studio](../../README.md#svm-studio) · [README.md#development](../../README.md#development) · [svm/studio.py](../../svm/studio.py) · [tests/test_studio.py](../../tests/test_studio.py) · [tests/test_editor_motion.py](../../tests/test_editor_motion.py) | 将结尾改为能力边界说明，列两入口及各自真实可编辑范围。 |
| Video | README 开头正确列出 039 对照、显式引导平移及本地盔甲研究。缺少可单独调用的 S11D 入口和输入限制。[README.md#svm-studio](../../README.md#svm-studio) · [svm/cli.py](../../svm/cli.py) · [spec/59-deterministic-video-frame-ingestion.md](../../spec/59-deterministic-video-frame-ingestion.md) · [tests/test_video_ingestion.py](../../tests/test_video_ingestion.py) | 增加摄取、D1 和研究路径索引。把 AVI/FFV1、二值、整数时间、显式选择与只读证据边界写入摘要。 |
| Bitmap Trace | PNG→显式 `CreatePath → PathToPolygon`、可选 GPL-2.0-or-later `potracer`、重追踪预览和接受均准确。多组件表述需补充「顶层 contour tree」口径，避免把孔洞里的填充岛按连通域另计。[README.md#deterministic-bitmap-trace](../../README.md#deterministic-bitmap-trace) · [spec/13-bitmap-trace-adapter.md](../../spec/13-bitmap-trace-adapter.md) · [spec/14-structured-trace-components.md](../../spec/14-structured-trace-components.md) · [tests/test_structured_trace_components.py](../../tests/test_structured_trace_components.py) | 补不透明 PNG 和大小限制，并明确嵌套岛、matcher 版本及范围。 |
| POP | README 缺少 POP 导入、覆盖和显式 Group 提升的能力入口。仓库有冻结真实 continuation 复跑记录、适配器与测试。[README.md](../../README.md) · [spec/26-pop-output-adapter.md](../../spec/26-pop-output-adapter.md) · [spec/27-pop-structure-reconciliation.md](../../spec/27-pop-structure-reconciliation.md) · [spec/28-conservative-group-candidates.md](../../spec/28-conservative-group-candidates.md) · [spec/29-explicit-group-promotion.md](../../spec/29-explicit-group-promotion.md) · [tests/test_pop_real_runner_evidence.py](../../tests/test_pop_real_runner_evidence.py) | 说明输入是 Operation-Prefix Continuation 快照，列出矩形/椭圆回放、覆盖证据与 Group 提升条件。 |
| LayerPeeler | README 对固定外部快照、清单版本和经 SVG 子集生成可渲染结构的描述与实现吻合。[README.md#layerpeeler-research-output](../../README.md#layerpeeler-research-output) · [spec/19-layerpeeler-output-adapter.md](../../spec/19-layerpeeler-output-adapter.md) · [svm/adapters/layerpeeler_output.py](../../svm/adapters/layerpeeler_output.py) · [tests/test_layerpeeler_output_adapter.py](../../tests/test_layerpeeler_output_adapter.py) | 保持边界，补 `source_layer` 的顺序语义和按层追溯入口。 |
| LayerD | README 正确把 RGBA、分类与提取顺序归为证据，接受得到中性非渲染 Region。[README.md#layerd-raster-layer-evidence](../../README.md#layerd-raster-layer-evidence) · [spec/20-layerd-output-adapter.md](../../spec/20-layerd-output-adapter.md) · [svm/adapters/layerd_output.py](../../svm/adapters/layerd_output.py) · [tests/test_layerd_output_adapter.py](../../tests/test_layerd_output_adapter.py) | 可补充规范 RGBA8 filter-0、关闭 OCR 和固定分类策略。 |

## Schema、示例与既有文档

- Document Format v0.1 对当前参考实现给出规范，同时仍是公开冻结前的开发草案。Schema 已有 `structural_relations`、`temporal_identities`、`motion_target_bindings` 等接受后记录。视频与分析工件采用各适配器的独立契约。DOC-001 的建议接口需独立评审。[README.md](../../README.md) · [spec/02-document-format-v0.1.md](../../spec/02-document-format-v0.1.md) · [schema/svm-document-v0.1.schema.json](../../schema/svm-document-v0.1.schema.json)

## D1

**冻结记录**　[Spec 60](../../spec/60-phase1-d1-freeze.md) 保存两份 Document 摘要。[回归断言](../../tests/test_phase1_demo.py) 只将 CRLF 归一化为 LF，再计算 SHA-256。下列结果只适用于 [039 配置](../../examples/039-controlled-video-editable-svm/config/phase1-demo.json) 的固定 AVI、显式选择与绑定。

**本次实测**　在仓库根目录执行 `python -m svm demo-phase1 --output-directory build/doc001-d1`，使用此前不存在的输出目录。读取 `documents/` 下两份文件，各有 12 条轨道，两份摘要都与冻结记录一致。

| 文件 | SHA-256 |
| --- | --- |
| recovered.svm.json | `e18a3af9054161a3c72b021df2e81522bde428543425dd256944b469bf42484a` |
| edited.svm.json | `53871073fbf8507c52861731e4b2b812e471472027f613beef5493dc815343e1` |

**通用校验差异**　用 `jsonschema.Draft202012Validator` 加载[仓库 Schema](../../schema/svm-document-v0.1.schema.json)，对上表第一份文件逐条收集 `iter_errors`。共 26 条诊断，涉及两处 Entity 与八条轨道。`/entities/3` 和 `/entities/5` 各缺一个 `name`。轨道索引 2–7、10、11 的 provenance 产生 8 条类型约束、8 条作者化标识枚举、4 条额外属性和 4 条必填属性诊断。专用恢复成功不代表通用 Schema 校验通过。本次没有放宽 Schema。对 [Spec 62](../../spec/62-keyframe-candidate-inference.md) 候选的通用互换能力仍待独立核验。

**解码策略**　[039 说明](../../examples/039-controlled-video-editable-svm/README.md) 提到版本差异只警告。[实际解码入口](../../svm/video_ingestion.py) 的 `_decode` 会同时检查 wheel `opencv-python-headless==4.14.0.94` 和运行时 `cv2.__version__ == "4.14.0"`。在测试进程中分别替换版本读数，两种失配都触发 `VideoIngestionError`。这是对拒绝逻辑的实测，未安装其他版本比较解码质量。配置指定角色、选择器和绑定，[观测与恢复](../../svm/recovery_orchestration.py) 仍使用像素证据。

## Studio 相机与复核边界

**普通工程**　[Inspector](../../editor/studio/studio.js) 为已有相机的空闲通道提供建轨表单。[服务端](../../svm/studio.py) 通过 `preview-edit-camera` 处理建轨、补键和改值。预览不写入 Document，接受建轨时首键固定在 tick 0。旧 `track-keyframe` 拒绝相机写入。用 Demo 004 调用 Studio 动作，在 tick 48 建立 position.x 轨道，首键位于 tick 0，值为 128。随后在 tick 48 补键并把值从 136 改为 142，键 ID 和时间均保持不变。具体操作见[入口表](EDITABLE_SHAPE_SPEC.md)和 [R10 契约](../technical/camera-motion-authoring-r10.md)。

**D1 受控对照**　用上文产物打开 Studio，调用 `recovery` 动作，四条相机轨道的来源均为 `ObservedCameraTrack`。逐轨用 `track-keyframe` 在 tick 11 和 12 请求改值，再分别请求 `preview-edit-camera` 的 `create`、`add`、`edit`。20 次请求均被拒绝，Revision 和 Document 保持不变。以 position.x 为例，tick 12 已有键仍受来源保护。Group 位移的预览与接受另行处理。

**复现与范围**　在仓库根目录执行 `python -m unittest discover -s tests -p "test_studio_camera_motion_r10.py" -v`。对照[测试文件](../../tests/test_studio_camera_motion_r10.py)中 CAM1/2 的普通相机正例、CAM4 的观测轨道保护和 CAM7 的 D1 对照。上述 20 次请求为本轮额外实测。浏览器交互和跨域集成未在本轮重验。
