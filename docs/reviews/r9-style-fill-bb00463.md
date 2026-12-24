# SVM R9 独立审查 · PASS

**审查对象 `bb00463c43d80f4a11089371bdb21afdcb237a97`，F1–F6 通过，阻断清单为空。** 平台 Codex，实际模型 `gpt-6.2-sol`，Extra High（`xhigh`）。独立检出保持干净，复跑结果及作业日志绑定同一候选。

| 对象 | SHA |
| --- | --- |
| 实际审查 checkout、集成分支、Edge 和 Push CI 四格 checkout | `bb00463c43d80f4a11089371bdb21afdcb237a97` |
| 派工基线、核对时上游 main | `2fc3ff34720ffdf53eb609a0cc57f95836dca348` |
| 策划签收契约 §1–7 | `ce1961cf054a0efd2ad43eae04de6a27230ad89d` |
| 策划签收记录提交 | `069aaeb931c28db76a69beef19ac696a1a468cca` |
| 实践 | `1cc886cfe303f3f653d39e3894526b30bfa0f241` |
| 独立测试 | `6ed77fd3a99197dd3dc187aeb196857afd0da8d8` |

基线、契约、实践、测试均为候选祖先。契约文件与签收 SHA 无内容差异。生产改动限于 Studio 前端、HTTP 分发以及共享 Editor Session。Core Change Authority、Revision、Motion、ProposalAcceptor、Policy、SVG Renderer、Schema、R5/R6 数值范围、research 和 CI 工作流与基线一致。Push CI #325 是本候选的实际运行，未发现该候选的 pull_request 工作流记录。[冻结契约](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/ce1961cf054a0efd2ad43eae04de6a27230ad89d/docs/technical/style-fill-authoring-r9.md) · [候选策划记录](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/bb00463c43d80f4a11089371bdb21afdcb237a97/docs/planning/style-fill-r9.md)

## F1–F6 独立复验

| 验收 | 结果 |
| --- | --- |
| F1 原子建轨、版本 | Demo 002 有 Style 的 `entity:a-face` 在 tick 48 取样建轨，首键固定为 tick 0。普通 Proposal 的两条 Change 为 `CreateStyleTrackChange` 和 `AddKeyframeChange`，一个子 Revision。默认基础 fill、显式颜色、默认及显式 hold、有效 timebase、旧版本升级、Camera v0.6 保留均通过。无 Style、重复目标、不兼容 v0.1 轨道或非 hold 插值拒绝，状态保留。 |
| F2 补键、值身份及 hold | 正常 HTTP 原始字面值通过。`none`、混合大小写六位及八位 HEX 保留原字符串，同值改值拒绝，大小写变化可持久化。补入相同采样颜色仍创建显式新键。移动播放头至 tick 72 后确认，仍写原指定键。tick 23/24/47/48/95/96、首尾钳制和末键保持均验证，含 tick 0 改值、身份冲突及稳定后缀。基础 Style、geometry Value ID、opacity、其它轨道保持。 |
| F3 权限 | `create_style_track`、`add_keyframe` deny 的普通 open 返回 Schema 400。Core-valid `add_keyframe` deny 仅在装载夹具时绕过 Schema，随后真实 Policy 拒绝独立补键以及建轨首键。`set_keyframe_value` deny 正常开档 200，在预览和恢复真实 Policy 后的接受阶段返回 403。`create_style_track` 的 403 则使用 Policy 层注入，断言真实登记 intent 及无部分写入。 |
| F4 失败原子性、历史及候选 | 独立回归替换、取消、并发确认、重开同一快照、Undo/Redo、响应投影失败与失效令牌。失败操作保留头修订、Document、DAG、Runtime、Redo 和原活动候选，解除故障可重试。合法格式的过期令牌返回 409。 |
| F5 Edge 保存与正式导出 | Demo 002，22 个操作、9 组下载，建轨、补键、改值分别验证活动预览、取消后与接受后的正式保存及导出。9 对固定取景 FINAL SVG 重开前后逐字节一致。附加 Edge 探针独立确认真实画面 DOM 的 none、alpha、大小写往返。 |
| F6 回归 | R1、R5、R6、R7、R8、旧数字改值和片段回归通过。真实 Phase 1 工程拒绝三个 R9 operation，保持旧锚定接受及来源展示。另在 R9 确切 SHA 独立运行 R8 Edge，22 个操作及 8 对重开样本通过。 |

Fill 和 opacity 使用同一 Style 编辑准备方法，按不同属性和类型生成既有 Change，经普通 Proposal 暂存。接受再次验证 Policy，并用隔离 Runtime 准备普通开档及当前取样的渲染响应。前端 Fill 使用文本输入，保留完整颜色字符串。 [Session](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/bb00463c43d80f4a11089371bdb21afdcb237a97/svm/editor_motion.py#L245-L375) · [取消与接受](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/bb00463c43d80f4a11089371bdb21afdcb237a97/svm/editor_motion.py#L643-L682) · [重开及安全检查](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/bb00463c43d80f4a11089371bdb21afdcb237a97/svm/studio.py#L349-L430) · [HTTP 路由](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/bb00463c43d80f4a11089371bdb21afdcb237a97/svm/studio.py#L727-L752) · [Inspector](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/bb00463c43d80f4a11089371bdb21afdcb237a97/editor/studio/studio.js#L411-L495)

## 独立附加复现

### 颜色字面值和实际浏览器计算颜色

用真实 Edge 打开 Demo 002，选择 `entity:a-face`，在 Inspector 输入混合大小写八位 HEX `#a1B2c380` 建轨。在 `track:a-body-fill` 的 tick 24 补 `none`、tick 48 改 `#ff6b8a80`，均移动播放头后接受。保存重开，在实际 artboard 的 Entity 外层及继承 Fill 的真实几何节点读取 `getAttribute("fill")` 和 `getComputedStyle().fill`。

| tick | A Body 原始 SVG 属性 | 实际计算 Fill |
| --- | --- | --- |
| 23 | `#7C5CFC` | `rgb(124, 92, 252)` |
| 24、47 | `none` | `none` |
| 48、95 | `#ff6b8a80` | `rgba(255, 107, 138, 0.5)` |
| 96 | `#56C596` | `rgb(86, 197, 150)` |

A Face 在以上六个 tick 始终保留 `#a1B2c380`，几何节点计算 Fill 为 `rgba(161, 178, 195, 0.5)`。两 Entity 的独立 opacity 保持 1。该版本 Edge 的 CSS 序列化将 `80` alpha 显示为 `0.5`，第一次额外探针的计算颜色断言曾使用 `0.502`，按浏览器实际 CSS 序列化修正后通过，原始属性、文档及导出仍核对完整八位字面值。再在 UI 将 tick 48 的 `#ff6b8a80` 改为 `#FF6B8A80`，接受后 SVG 字面值确实改变，计算 Fill 保持相同。

追加复跑基于外部临时脚本 `svm-r9-review-bb00463-computed-edge.cjs`，SHA-256 `31668026bceecd300f31873df5152c943a38997131e3940c57701f67f46f7834`，原始 report SHA-256 `d06776422da01eb2caf591cd1c85bd4dea53b185b6e340654059b2ce782bee21`。[候选 Edge 固定取景夹具](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/bb00463c43d80f4a11089371bdb21afdcb237a97/tests/studio_style_fill_r9_edge.cjs#L110-L215)

### R8 持久身份回归

同一 Demo 002 工作副本分别在派工基线和 R9 候选执行 opacity 的三个相同输入。a-face 在取样 tick 24 新建 `0.625` 的 ease-in-out 首键，halo 在 tick 12 补 `0.55`，halo 原 tick 24 改 `0.55`，均在 tick 48 接受。两套实现中的候选目标、Track ID、Keyframe ID、Proposal ID、Transaction ID、接受 Revision、接受文档与 SVG Hash 全相同，另比对各操作 tick 0/6/12/24/48/192 的 18 对 SVG Hash，全相同。会话令牌按每次预览重新签发，比较中剔除。脚本位于外部临时文件 `svm-r9-review-r8-parity.py`。

## 命令及结果

| 命令或证据 | 结果 |
| --- | --- |
| `python -B -m unittest -v test_studio_style_fill_r9 test_style_motion test_motion_revision test_studio_style_opacity_r8 test_studio test_studio_group_keyframe_edit_r7 test_studio_group_keyframes_r6 test_studio_group_motion_r5 test_anchored_regeneration`，`PYTHONPATH=tests` | 103 项通过，166.147 秒 |
| `python -B -m unittest discover -s tests -v` | 626 项通过，831.607 秒 |
| `python -B -m unittest -v research.studio-motion-reconstruction.test_armor_validation` | 7 项通过，1.191 秒 |
| `node tests/studio_style_fill_r9_edge.cjs`，`SVM_R9_EXPECT_SHA=bb00463c43d80f4a11089371bdb21afdcb237a97` | Edge 159.0.4402.55，Playwright Core 1.58.2，退出 0，22 个操作、9 对重开样本。原始 report SHA-256 `033e6e37f20dc171ec8b95afe2d14bca1b2d8961cbdf049cf2434f0f10432e0c` |
| 额外计算颜色与大小写 Edge 探针 | 同候选通过 |
| `node tests/studio_style_opacity_r8_edge.cjs`，`SVM_R8_EXPECT_SHA=bb00463c43d80f4a11089371bdb21afdcb237a97` | 同候选退出 0，22 个操作、8 对重开样本。原始 report SHA-256 `d58d6a0cb2255c13c33aa1dcd0d1734d6f0ebed89ebcba2a34701c97bc7794ea` |
| Ruff format、Ruff check、Pyright、JS 语法、`git diff --check` | 全部通过 |
| [Push CI #325](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50510671859) | Windows/Linux × Python 3.11/3.12 四格均完成成功，逐格 `git log -1 --format=%H` 为本审查 SHA，每格 626 项全套测试和 7 项 Armor 通过。 |

[Ubuntu 3.11](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50510671859/job/155854038152) · [Ubuntu 3.12](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50510671859/job/155854038335) · [Windows 3.11](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50510671859/job/155854038349) · [Windows 3.12](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50510671859/job/155854038406) · [HTTP/Edge 复跑说明](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/bb00463c43d80f4a11089371bdb21afdcb237a97/tests/studio_style_fill_r9.md)

## 双向替换补验与发布复核

在同一固定候选 `bb00463c43d80f4a11089371bdb21afdcb237a97` 的干净工作树上通过正常 HTTP 依次准备 Halo opacity 的 tick 24 改值 `0.5`、A Body Fill 的 tick 24 补 `none`、相同 Halo opacity 候选、相同 Fill 候选、再一次相同 Fill 候选，共获五个不同的会话令牌。各自的持久 Track 和 Keyframe ID 在相同意图间一致。双向替换后旧确认及旧取消均返回 409，无令牌的 R8/R9 确认及取消返回 400，错误属性类型请求返回 400，当前活动候选及已接受快照完整保留。

用最后的 Fill 令牌确认时注入 `Studio._project` 故障，返回 400 且状态保持。解除故障后同一个完整 Revision 与令牌发起两次并发确认，HTTP 结果为 `[200,409]`，修订图只增加一个子 Revision。确认取样 tick 为 72，实际仅在 A Body 的 tick 24 插入 none，Halo 原 tick 24 值仍为 0.8。外部临时脚本 `svm-r9-bb00463-two-way.py`，SHA-256 `2a0c3956f4fc4e78b5d84bebab7140b9abbc87e34a072b384d6cfc12eb9f3522`，1 项通过，0.976 秒。

Golden O 回归包含于已通过的独立专项。冻结契约和策划记录明确 C R1-002 仍为 DRAFT、C G1 与 Phase 1 D1 各自验收。 [权限及候选分发](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/bb00463c43d80f4a11089371bdb21afdcb237a97/svm/studio.py#L461-L535) · [领域门禁](https://github.com/Gay-wushuang/Structured-Vector-Motion/blob/bb00463c43d80f4a11089371bdb21afdcb237a97/docs/planning/style-fill-r9.md#L58-L59)

核对上游发布提交 `c7b765dab74e312d2ca271a5f540283bd409b6fc`，该提交包含已签收候选，二者唯一文件差异为 `docs/planning/style-fill-r9.md`。发布 Push CI #327 四格逐一核对实际 checkout 均为发布 SHA，每格通过 626 项全量和 7 项 Armor。候选的独立本机和 Edge 复跑仍绑定上述固定候选。 [发布差异](https://github.com/Gay-wushuang/Structured-Vector-Motion/compare/bb00463c43d80f4a11089371bdb21afdcb237a97...c7b765dab74e312d2ca271a5f540283bd409b6fc) · [发布 CI #327](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50619497262) · [Windows 3.11](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50619497262/job/156193670656) · [Ubuntu 3.11](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50619497262/job/156193670896) · [Windows 3.12](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50619497262/job/156193670985) · [Ubuntu 3.12](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/50619497262/job/156193671006)
