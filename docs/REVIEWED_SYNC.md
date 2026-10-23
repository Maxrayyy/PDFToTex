# 已审核 TeX 同步到追溯目录

`scripts/sync-reviewed-tex.py` 对固定 Overleaf 快照做本地核对和同步，按批次跨 U1/U2/U3 汇总原 PDF。每份 PDF 都有对应已审核 TeX、已知分片齐全且没有名称或内容冲突，才允许该批次写入。仅数量相等不能证明完整。

## 输入与边界

运行配置位于仓库外，包含：

- `pdf_roots`：原 PDF 根目录列表。
- `target`：已建批号目录的追溯根目录。
- `inventory`：项目清单 JSON；每个项目有 `unit`、固定 `commit`、`files`；每个文件记录 Git 路径 `path` 和 blob `oid`。
- `snapshots`：下载快照根目录，文件保存为 `<unit>/<原 Git 路径>`。下载时固定提交，通过 Git archive 流式传到本地，避免服务器另存整个项目。
- `reviewed_files`（可选）：`{单元: [精确 Git 路径]}`，仅用于用户明确确认已审核、暂不在网站移动的文件。逐文件和逐项目限定，清单外的待审核文件仍不计入；报告的 `review_basis` 记录 `user_confirmation`，不伪造网站目录状态。
- `aliases`：人工确认的批号别名到正式批号的映射，目标目录必须已存在。编号差异不能仅凭相似度自动合并。
- `split_counts`：扫描文件主名到已确认的分片总数。可对照发布拆分清单和完整项目目录；只看到一个已审核分片不能推断文件完整。

默认仅取路径分量中包含精确“已审核”目录的 TeX。仍在“待审核”目录的文件，即使文件名写着“已审核”，也不会自动纳入；用户明确确认的例外用 `reviewed_files` 逐项列出。用原 PDF 主名匹配带审核标记或人名的文件名；同步后统一为 `<PDF主名>.tex`，拆分文件保留 `_partN`。原始路径、提交、校验值及 PDF 对应关系保存在报告中。

`-01` 等数字后缀保持独立；无匹配批号的源文件进入 warnings。同名不同内容、完整版本与分片同时出现、缺分片等情况阻止对应批次同步。已存在且内容一致的目标文件跳过，内容不一致则暂缓该批次。同步过程不编译或修改 TeX 内容，不调用模型，不修改 Overleaf。

## 执行

```bash
python3 scripts/sync-reviewed-tex.py --config /path/config.json --report /path/plan.json
python3 scripts/sync-reviewed-tex.py --config /path/config.json --report /path/result.json --apply
python3 -m unittest discover -s scripts -p test_sync_reviewed_tex.py -v
```

下载快照后先生成计划，核对别名和分片数量，再执行 `--apply`。执行前重新校验源文件与全部目标冲突；复制后校验 SHA-256。报告包含本次固定提交，后续 Overleaf 编辑应重新获取快照再运行。

## 2026-10-23 执行记录

运行资料位于工作区 `data/operations/reviewed-sync-20261023/`：配置、三个项目的 Git 清单、下载快照、计划、执行结果、摘要及逐文件缺失 CSV 均保存在此处。

- 已审核快照：U1 333 份、U2 54 份、U3 294 份 TeX。
- 完整批次：32 个，对应 402 份原 PDF，含拆分后共 413 份 TeX。
- 暂缓：32 个批次；不属于已建批号目录的 5 份溶液配置记录单独列出。
- 本轮最终确认 `A37Z2202707004 → A37Z2202507004`；该批合并后仅 1/9 份满足审核条件，暂缓同步。
- 413 份本地产物均与快照 SHA-256 一致；下载快照另与 Git blob 逐一校验；暂缓批次未写入文件。
- 6 项针对性测试通过，覆盖跨单元完整性、装饰名称、数量相同但身份错误、分片缺失、显式别名、目标冲突及快照变化。
