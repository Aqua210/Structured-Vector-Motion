# A-011 真实照片与人工标注数据接入规范

状态：实验性接入规范，未冻结。不是正式 Schema，不修改 Document Format。任何真实照片进入实验前，必须先满足本规范的授权、来源和标注要求。

## 1. 基本原则

1. **来源真实**：只有经授权的真实照片可以标记 `source_kind: "real-photo"`。合成图、渲染图、A-010 的 `naturalistic-synthetic` 场景不得标记为真实照片。
2. **授权优先**：没有明确许可证/书面授权的照片不得进入仓库、测试或报告。
3. **可见支持优先**：几何转换只消费可见像素支持域；完整对象轮廓只是人工测量真值，不能用于补全。
4. **不推断身份**：对象 ID 是帧内标注身份；不得由 Geometry Digest、component digest、面积或位置推断对象身份。
5. **不推断图层**：图层归属必须由人工标注；二值 Mask 不含图层，禁止从重叠/包含关系推断前后层级。
6. **来源可追溯**：原图、派生灰度图、二值 Mask、标注、裁剪窗口各自内容寻址，记录转换参数。

## 2. 必填清单

| 类别 | 字段 | 要求 |
| --- | --- | --- |
| 授权 | `license` | 许可证名称或书面授权编号 |
| 授权 | `rights_holder` | 权利人/作者 |
| 授权 | `redistribution` | `allowed` / `internal-only` / `denied` |
| 授权 | `evidence` | 授权文件路径或 URL/编号；不得为空 |
| 原图 | `path` | 仓库内相对路径 |
| 原图 | `sha256` | 原图字节摘要 |
| 原图 | `width` / `height` | 原始像素尺寸 |
| 原图 | `color_space` | `sRGB` / `grayscale` / 其他明确说明 |
| 原图 | `bit_depth` | 8 / 10 / 16 等 |
| 原图 | `exif_orientation` | `applied` / `none`；记录是否已规范化 |
| 采集 | `camera` / `lens` | 可未知，但必须显式写 `unknown` |
| 采集 | `scale` | 物理比例或 `unknown` |
| 派生 | `gray8` | 灰度化方法/路径与 SHA |
| 派生 | `threshold` / `polarity` | 整数阈值与 `dark`/`light` |
| 派生 | `binary_mask` | 0/255 PNG 路径与 SHA |
| 对象 | `id` | 帧内标注 ID，不得声称跨帧身份 |
| 对象 | `visible_mask` | 逐对象可见支持 Mask 路径；可选但推荐 |
| 对象 | `complete_polygon` | 完整外轮廓；只作测量真值 |
| 对象 | `holes` | 完整对象孔洞 |
| 对象 | `visibility` | `full` / `occluded` / `cropped` / `unknown` |
| 对象 | `layer` | 人工图层序号；数字越大越靠前 |
| 对象 | `completion_evidence` | `none` / `manual` / `external`；默认 `none` |
| 帧 | `frame_index` / `tick` | 若来自视频，必须与来源清单一致；静态图可省略 |

## 3. 标注规则

- 坐标原点：左上；x 向右；y 向下；单位像素；不做隐式缩放、旋转、letterbox 或半像素偏移。
- `visible_mask`：只标可见像素；不得包含被遮挡或画幅外部分。
- `complete_polygon`：标完整对象轮廓，包含被遮挡/画幅外部分；不得反过来用于生成可见 Mask。
- 孔洞必须显式标注；嵌套岛必须作为独立对象或独立孔内对象标注，并记录父子/包含关系的人工说明。
- 多对象粘连必须分别标注 `id`、`visible_mask` 和 `complete_polygon`；不得因为二值 Mask 合并而合并标注。
- 触边对象必须记录 `visibility: "cropped"` 与裁剪窗口；不得自动补全。
- `layer` 必须由标注者给出；不得由 Mask 的连通性、面积或包含关系推断。
- 禁止用 Geometry Digest、component digest、AABB 或面积作为对象身份/图层依据。

## 4. 最小数据集建议

- 至少 10 张真实照片，覆盖室内/室外、强/弱光、低/高对比度。
- 至少 3 类对象；每类至少 3 个实例。
- 必须包含：单对象、无孔；多孔；孔内嵌套岛；多对象粘连；触边裁剪；部分遮挡；小对象（< 32×32）。
- 每张照片至少一份人工标注；关键样本建议双人标注并记录裁决。
- 真实照片与标注必须版本化；替换图片必须产生新 SHA，不得复用旧标注 ID。

## 5. 示例 manifest

```json
{
  "schema": "svm-a011-real-photo-manifest-0.1",
  "source_kind": "real-photo",
  "image": {
    "path": "photos/scene-001.png",
    "sha256": "sha256:<64-hex>",
    "width": 1920,
    "height": 1080,
    "color_space": "sRGB",
    "bit_depth": 8,
    "exif_orientation": "applied"
  },
  "authorization": {
    "license": "CC-BY-4.0",
    "rights_holder": "<name>",
    "redistribution": "allowed",
    "evidence": "licenses/scene-001.txt"
  },
  "capture": {
    "camera": "unknown",
    "lens": "unknown",
    "scale": "unknown"
  },
  "derived": {
    "gray8": "derived/scene-001-gray8.png",
    "gray8_sha256": "sha256:<64-hex>",
    "threshold": 128,
    "polarity": "dark",
    "binary_mask": "derived/scene-001-mask.png",
    "binary_mask_sha256": "sha256:<64-hex>"
  },
  "objects": [
    {
      "id": "obj-001",
      "visible_mask": "masks/obj-001-visible.png",
      "complete_polygon": [[120, 80], [420, 90], [430, 360], [110, 350]],
      "holes": [],
      "visibility": "full",
      "layer": 3,
      "completion_evidence": "none"
    }
  ],
  "frames": [
    {"frame_index": 0, "tick": 0}
  ]
}
```

## 6. 拒绝条件

- 没有许可证/授权证据，或 `redistribution: "denied"`。
- 合成图、渲染图、生成图标记为 `real-photo`。
- 原图 SHA 与 manifest 不一致，或图片被替换但未更新 SHA。
- 缺少 `visible_mask` 却声称完整对象几何。
- 完整轮廓被用于补全可见 Mask，或自动生成遮挡部分。
- 用 Digest/AABB/面积推断对象身份或图层。
- 标注坐标与图像尺寸不一致，或存在未记录的缩放/裁剪。
- 双人标注冲突未裁决。

## 7. 与 A-010 的关系

A-010 的 `naturalistic-synthetic` 数据继续作为离线回归夹具，但**不得**复制、改名或标记为真实照片。真实照片到位后，应新增独立目录与 manifest，不覆盖 A-010 数据。
