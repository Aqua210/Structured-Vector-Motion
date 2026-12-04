# CI-011 · A 域原型测试纳入 GitHub Actions 报告

基线：`29675244270e112a1e7134b83744b8ff15e9e4aa`
当前 HEAD：`29675244270e112a1e7134b83744b8ff15e9e4aa`
代码修改范围：仅 `.github/workflows/ci.yml`。未修改 A-012/A-013 实现代码，未推送、未合并；本文件是交付报告。
工作区中的 A-013 未跟踪文件与其他工作线修改不属于本任务交付。

## 1. 问题

`prototype/mask_geometry/tests/test_a012.py` 位于主测试目录 `tests/` 之外，现有 CI 的
`python -m unittest discover -s tests -v` 不会发现它。A 域原型的 A-009–A-012 回归因此只在本地执行。
A-013 的新测试同样位于该目录，需要同一独立步骤自动发现。

## 2. Workflow 修改

在现有 `quality` job 的 `Run tests` 之后新增独立步骤，保留原有四组矩阵与全部既有步骤：

```yaml
      - name: Run A-domain mask geometry prototype tests
        id: a_domain_tests
        shell: bash
        run: |
          set -o pipefail
          python -m unittest discover -s prototype/mask_geometry/tests -v 2>&1 | tee prototype-mask-geometry-tests.log

      - name: Upload A-domain prototype test log on failure
        if: failure() && steps.a_domain_tests.outcome == 'failure'
        uses: actions/upload-artifact@v4
        with:
          name: prototype-mask-geometry-tests-${{ matrix.os }}-py${{ matrix.python-version }}
          path: prototype-mask-geometry-tests.log
          if-no-files-found: warn
```

说明：

- 矩阵保持原样：`os: [ubuntu-latest, windows-latest]` × `python-version: ["3.11", "3.12"]`，共四组。
- 新步骤没有 `if` 条件，因此四组环境都会执行。
- 使用 `set -o pipefail`，`tee` 不会吞掉测试失败退出码。
- `tee` 写出完整日志；失败时按矩阵上传 artifact，GitHub Actions 的 job 日志也保留完整输出。
- 未添加 `continue-on-error`、未排除任何测试、未使用 skip。
- `unittest discover` 默认匹配 `test*.py`；未来加入的 `test_a013.py` 会自动被发现，无需再次修改 workflow。

## 3. Workflow 结构验证

使用 PyYAML `safe_load` 解析修改后的 workflow：

```text
matrix = {'os': ['ubuntu-latest', 'windows-latest'], 'python-version': ['3.11', '3.12']}
target_steps = 1  (Run A-domain mask geometry prototype tests)
failure_upload_steps = 1
total_steps = 24
```

原 workflow 的 22 个步骤全部保留；新增 2 个步骤（A 域测试、失败日志上传）。

## 4. 本地执行结果

执行环境：Windows，Python 3.12.10，仓库 `.venv`，依赖按 CI 的
`.[dev,geometry,svg,trace,analysis]` 安装。

A-009–A-012 与 `test_mask_geometry`：

```text
.venv\Scripts\python.exe -m unittest discover -s prototype/mask_geometry/tests -v

test_a009 ... 8 tests
test_a010 ... 8 tests
test_a011 ... 10 tests
test_a012 ... 13 tests
test_mask_geometry ... 28 tests

Ran 67 tests in 34.442s
OK
```

A-012 的 13 项测试全部通过，包括非二值拒绝、对角接触差异、一像素噪声、细线退化、复杂孔洞、高噪声、RSS 测量、manifest 接受/拒绝与 CLI 退出码。

当前工作区已出现 A-013 的新测试文件（本任务未修改它），同一 discovery 命令自动发现并执行：

```text
.venv\Scripts\python.exe -m unittest discover -s prototype/mask_geometry/tests -v

Ran 87 tests in 36.858s
OK (skipped=2)
```

- A-013 测试被自动发现，说明后续 `test_a013.py` 提交后无需再次修改 workflow。
- 2 个 skip 来自 A-013 自身的 Windows symlink 权限保护（`symlinks are unavailable on this host`），不是 CI 步骤添加的 skip，也未计入通过；Ubuntu runner 应实际执行这些用例。
- A-013 文件当前未提交，属于其他工作线；CI 只会在它进入提交后才看到它。

## 5. 四组环境覆盖

| 环境 | 矩阵配置 | 本次本地执行 | 结果 |
| --- | --- | --- | --- |
| Ubuntu Python 3.11 | 是 | 否（本机无 Linux/3.11 runner） | UNVERIFIED |
| Ubuntu Python 3.12 | 是 | 否（本机无 Linux runner） | UNVERIFIED |
| Windows Python 3.11 | 是 | 否（本机仅有 Python 3.12） | UNVERIFIED |
| Windows Python 3.12 | 是 | 是 | 67 tests OK；含 A-013 时 87 tests OK (skipped=2) |

任务要求不推送、不合并，因此无法触发 GitHub Actions 的四组 runner；未执行的3组不记为通过。
workflow 中矩阵与无条件的测试步骤是四组覆盖的静态证据。

## 6. 失败项清单

1. **A-013 格式检查（其他工作线引入，未修改）**
   - `prototype/mask_geometry/tests/test_a013.py:187`：`ruff format --check .` 要求换行，`ruff check .` 报 `E501`。
   - `prototype/mask_geometry/tests/test_a013.py:303`：`raise unittest.SkipTest(...)` 报 `B904`。
   - 这两个问题会使现有 `Check formatting` / `Lint` 步骤失败；本任务不修改 A-013 实现代码，需由 A-013 工作线修复。
2. **Windows symlink 跳过（不计为通过）**
   - A-013 的 symlink 安全用例在缺少符号链接权限的 Windows 主机上被测试自身 `SkipTest`；本地为 2 个 skip。Ubuntu runner 应执行，Windows runner 可能因权限跳过。
3. **未执行环境**
   - Ubuntu 3.11/3.12、Windows 3.11：不是测试失败，属于本次无法在本地复现的环境证据缺口，状态为 `UNVERIFIED`。
4. **A 域 unittest 失败项**
   - 已执行环境中 A-009–A-013 与 mask_geometry 无 unittest 失败。

若 CI 中 A 域步骤失败，失败测试名、完整 traceback 与 `-v` 输出会写入
`prototype-mask-geometry-tests.log`，并按矩阵上传为 artifact。

## 7. 复现

```powershell
# 本地等价命令
.venv\Scripts\python.exe -m unittest discover -s prototype/mask_geometry/tests -v

# 查看 workflow 中的矩阵与新增步骤
Select-String -Path .github\workflows\ci.yml -Pattern "matrix|A-domain|prototype/mask_geometry/tests"
```
