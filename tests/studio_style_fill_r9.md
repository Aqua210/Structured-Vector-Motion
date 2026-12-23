# R9 独立 Fill 验收

- 派工基线 `2fc3ff34720ffdf53eb609a0cc57f95836dca348`
- 冻结合约 §1–7 `ce1961cf054a0efd2ad43eae04de6a27230ad89d`
- 策划签收 `069aaeb931c28db76a69beef19ac696a1a468cca`
- 夹具提交 `aef543ef483437e9b11ecd25ca6e8ee2d510e48d`

| 项目 | 独立验收路径 |
| --- | --- |
| F1 | 正常 open、在 tick 24 或 48 预览建轨、两条真实 Change 与 tick 0 首键、版本/timebase、旧文档冲突、ID 碰撞 |
| F2 | 单一 Change 与完整 Document 对照、原始色值、实际 FINAL SVG、#112233 补帧后逐 tick 验证 24–47、hold 边界、末键和首键钳制、非法输入 |
| F3 | 当前/过期/消费令牌、公开 Schema、真实 Policy 与注入 Policy 分列 |
| F4 | 原子发布、相同请求新令牌、并发、取消、Undo/Redo 和故障后重试 |
| F5 | Edge 分别回放原始 Demo 002 与带 Style 的 CreatePath 工作副本，三项编辑、时间轴、活动候选期间及取消后下载、固定 tick 重开 |
| F6 | 数值及 R8 路由、片段、实际 Phase 1 对照，完整 unittest 复跑前轮测试 |

`set_keyframe_value` deny 通过公开 Studio open 装载。`add_keyframe` deny 使用 Core-valid
文档，测试仅在装载时绕过 Schema；建轨的首键采用 wildcard deny。对这两类权限，预览
和接受分别触发真实 Policy。`create_style_track` deny 仅在 Proposal Policy 层注入，
核对实际两项 intent 再拒绝建轨。普通 open 对此配置及 add_keyframe 配置均为 400。
每项拒绝后核对 HTTP 状态及 Document、Revision DAG、Runtime、历史和活动候选。

在精确 checkout 的仓库根目录运行以下命令。运行浏览器时使用已安装 Edge 与
Playwright Core，设置 `SVM_R9_EXPECT_SHA` 为完整候选、`SVM_R9_ARTIFACTS` 为独立
工件目录。必要时通过 `SVM_R9_PYTHON` 与 `SVM_R9_PLAYWRIGHT` 指定解释器和模块。
浏览器报告按 `fixture` 区分两套操作及样本，下载和截图分别存入 `demo/` 与
`styled-path/`。带 Style 的 CreatePath 工作副本沿用 Demo 002 的 Entity 和 Style。

```powershell
python tests/studio_style_fill_r9_fixtures.py
python -m unittest discover -s tests -p test_studio_style_fill_r9.py -v
python -m unittest discover -s tests -v
python -m unittest -v research.studio-motion-reconstruction.test_armor_validation
python -m ruff format --check .
python -m ruff check .
python -m pyright
python -m compileall -q svm tests
node tests/studio_style_fill_r9_edge.cjs
```

在实施合入前，预期新入口的正常请求因基线尚无该动作而失败。正式结果需要在同一个
整合候选 SHA 记录实际 checkout、Windows/Ubuntu × Python 3.11/3.12 四格及
Edge `report.json`，并核对全部强制检查。无真实运行记录时标记 NOT RUN。
