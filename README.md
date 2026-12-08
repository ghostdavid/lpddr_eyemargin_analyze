# LPDDR 眼图裕量分析工具

软件版本：v2026.11.20 · 项目标识：`lpddr_eyemargin_analyze`

本工具用于分析 LPDDR 眼图裕量。它读取参数扫描 CSV，分析各参数及其组合对眼图指标的影响，生成可离线查看的 HTML 报告和六个统计 CSV。

![使用示例数据生成的眼图裕量分析报告：左侧为报告目录，右侧为关键结论](docs/images/report-preview.png)

## 在 Windows 上使用

1. 在 Windows 11 x64 上复制完整的程序目录，双击其中的应用程序。运行成品无需安装 Python。
2. 选择一个或多个 CSV（按 Ctrl 或 Shift 多选）。每个文件独立分析；取消选择不会生成报告，单个文件失败也不会中断其余文件。
3. 根据结束提示打开对应的报告目录。例如，输入 `样本.xlsx.csv` 会在同级的 `样本.xlsx` 文件夹中生成 `report.html` 和统计 CSV。重复分析更新同名输出，不清空目录。请确保输入所在目录可写，且输出文件未被 Excel 等程序锁定。

## 准备 CSV

- 使用 UTF-8 编码（可带 BOM）。每行的 `Iteration` 必须非空且唯一。非空表头去除首尾空格后不能重名。
- 推荐布局：从 D 列开始连续放置结果指标，留一个空表头作分隔，再放扫描参数。结果必须是有限数值；参数可以是数字或文本，不能留空。
- 数据应覆盖所有独立扫描因子取值的全部组合，每个组合恰好一行。换一个 `Iteration` 并不能使重复配置有效；缺少组合或配置重复都会导致分析失败。

## 阅读报告

在电脑上，左侧“报告目录”会随正文滚动保持可见。点击章节或其下的指标即可直接跳转，例如在某个 `Data Rate` 下点选指标，查看该速率的贡献明细。窄屏上点顶部“报告目录”展开，选择后自动收起。

先看“关键结论”：整体排名解释全部配置的差异；若目标是调整某一速率下的参数，应看该速率的排名。点“贡献明细”查看占比，展开“对照三种贡献口径”比较主效应、总效应和交互均分贡献。固定参数不排名；联合因子的贡献不能拆给其中某一列。

展开“核对扫描参数与取值”可查看原始列的扫描范围。“显示指标”默认全选，仅影响页面。要复核排名，下载 `factor_contributions.csv`，按同一范围和指标比较；要定位优选配置，在 `optimal_configurations.csv` 中找到 `Iteration`，再回查输入 CSV。

有 `Data Rate` 时，报告按实际速率分组；没有时只分析整体。双裕量 Pareto 图用于比较 Jitter 与 Noise 裕量之间的取舍，仅在两项都存在且都勾选时显示。

## 从源码运行或打包

命令行分析只需 Python 3.8 或以上版本，无需安装第三方库：

```shell
python analyze_eye_margin.py "输入.csv"
```

没有可用的分隔区时，程序只识别内置的眼宽、眼高和两项裕量结果，并将名称含 `>` 的列及 `Data Rate` 识别为参数。若要指定其他参数列，在命令末尾追加 `--sweep-columns "列名1" "列名2"`；这个选项不用于指定结果列。

构建 Windows 目录版时，在 Windows x64 构建机上安装 Python 3.14 x64（含 Python Launcher 和 Tcl/Tk），然后在源码目录通过 PowerShell 运行 `.\build-windows.ps1`。脚本在独立虚拟环境中安装 PyInstaller，并按源码根目录的 `lpddr_eyemargin_analyze.spec` 构建；首次安装需访问软件包源。构建成功后，复制完整的 `dist/lpddr_eyemargin_analyze-v2026.11.20/` 目录，并运行其中的 `lpddr_eyemargin_analyze-v2026.11.20.exe`；不要只复制 EXE。

## 许可证

本项目采用 [CC BY-NC-SA 4.0（署名—非商业性使用—相同方式共享 4.0 国际）](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.zh-hans) 许可证，完整条款见 [LICENSE](LICENSE)。第三方内容仍遵循其各自许可证。
