# PodLabelCC

CloudCompare 2.14 的大豆豆荚点云实例标注插件。适用于 Windows x64 的 PythonRuntime。支持单株编辑、批量续标、几何点选、离线模型候选和点云清理。

**第一次使用可以直接做几何点选。** 只有使用 N 键浏览模型候选时才需要额外的预测文件。仓库不包含训练数据、PTFormer 权重或推理服务。编辑过程在本地完成。

## 安装

本项目测试的组合为 CloudCompare 2.14、PythonRuntime 内置 CPython 3.13 x64、Qt 6.8.3 和 NumPy 2.4.6。其他 Qt 或 Python 版本尚未验证。安装前请保存工作、退出 CloudCompare，确认程序目录可写。

1. 在 CloudCompare 的插件菜单中确认能找到 Python Plugin。程序目录应包含 `plugins\PythonRuntime.dll` 和 `plugins\Python\python.exe`。缺少这些文件时，先安装带 PythonRuntime 的对应 CloudCompare 版本。
2. 下载本仓库 ZIP 并解压，在含有 `install.py` 的目录打开 PowerShell。准备一套带 pip 的系统 Python 3.10 或更高版本。下方仅需把第一行改成自己的安装位置。
3. 先运行检查，看到 PASS 后再安装。

```powershell
$CC = 'C:\Program Files\CloudCompare'
python .\install.py --cc "$CC" --check
python .\install.py --cc "$CC"
```

安装器使用系统 pip 下载三个固定版本的 wheel，用 CloudCompare 自带的 Python 检查插件。依赖保存在插件的 runtime 子目录，Qt 动态库沿用宿主版本。检查模式只在临时目录试装。安装器遇到旧版插件会停止，避免覆盖。

### 离线安装

先在联网机器的仓库目录执行以下命令，再把仓库和 wheels 目录一起复制到目标电脑。

```powershell
python -m pip download --only-binary=:all: --no-deps --platform win_amd64 --python-version 313 --implementation cp --abi cp313 -r requirements.txt -d wheels
python .\install.py --cc "$CC" --wheels .\wheels --check
python .\install.py --cc "$CC" --wheels .\wheels
```

## 标注第一株

1. 重启 CloudCompare，进入 **插件 → Python Plugin → Plugins → PodLabel → 豆荚标注 · 批量工作区**。也可从已选中的单株点云进入，或打开符合下方格式的标注 TXT。
2. 选择单株目录和独立的结果目录。每个文件对应一株，支持 PLY、TXT、ASC，只读取当前层。首次使用可先放一份样本副本试标。使用未应用全局平移或缩放的点云。
3. 检查坐标单位。右键拖动旋转，中键拖动平移，滚轮缩放。左键点击豆荚中央，查看预选区域。相邻豆荚贴得很近时，旋转到另一面检查边界。
4. 按住 Shift 左拖补点，Alt 左拖擦除。画笔按可见面工作，点云孔隙可能露出后层，可开启缝隙保护。确认后按 Enter 写入实例编号。
5. 用 Ctrl+S 保存草稿。完成整株后按 Ctrl+Enter，工作区会切到下一株。重新选择同一对目录即可续标。

| 操作 | 快捷键 |
|---|---|
| 浏览下一模型候选、改为几何生长 | N、G |
| 调整几何范围 | [、] |
| 切换点选与圈选、矩形框选 | 空格、R |
| 闭合多边形、清空预选 | 右键、Esc |
| 隐藏已标、只看选区、切换缝隙保护 | H、I、B |
| 聚焦选区、复位视角 | F、Home |
| 撤销、重做 | Ctrl+Z、Ctrl+Y |
| 预览并删除选点 | Del |

**清理杂点**时，框选或圈选后按 Del，核对红色区域再确认。默认框选可穿透前后层，需要时先打开“仅可见面”。保持“保护已标”可降低误删风险。要取消实例编号，请双击实例后选择“退回未标”。擦除预选、取消编号和删除点是三种不同操作。

## 数据与续标

批量模式保留原文件，输出 `<文件名>_pods.txt`，每行八列为 `X Y Z R G B 1 instance_id`。ID 0 表示未分配，正整数表示该株内的实例。已删除点不导出。输入也支持九列 `X Y Z 1 0 instance_id Nx Ny Nz`，按灰色显示，导出时不保留法向量。

迁移前请保存草稿并完整备份结果目录，包括 `point_index`、`backup`、`PodLabel.progress.json` 和 TXT。工作区会检查来源目录、点坐标和点序。保留原始输入，避免重新排序、覆盖或重采样。单株模式写回 CloudCompare 后还需另存 BIN 或导出 TXT。

## 可选的模型候选

默认设置目录为用户主目录下的 `.podlabel`。可在启动 CloudCompare 前设置环境变量 `PODLABEL_HOME`。候选放在该目录的 `AL1_PWC` 子目录。重开单株时重新匹配。**N 为灰色**时请核对文件名、点数和点序。没有缓存仍可直接点击荚体。多个候选可能重叠，必须人工确认。

例如 `D001A2P3_plant_cm_200k.ply` 对应 `AL1_PWC/D001A2P3.npz`。当前接口使用 D 加三位数字、一个英文字母、数字、P 和数字组成的植株编号。仅支持原始 200,000 点的此类缓存。

| NPZ 键 | 内容 |
|---|---|
| plant | 植株编号字符串标量 |
| xyz | 输入 XYZ 按原点序转换为小端 float32、C 连续布局后的 SHA-256 十六进制字符串 |
| bits | uint8 数组，形状为候选数 × 25000。每行由 numpy.packbits 按默认位序压缩一个布尔掩膜 |
| scores | 与候选一一对应的置信度向量 |

## 故障排查与卸载

- 菜单未出现时，检查 PythonRuntime 是否启用，安装目标是否为当前启动的 CloudCompare，并重新运行检查。
- 若提示 Qt 或 DLL 不匹配，核对宿主版本，避免用系统 PySide6 覆盖 CloudCompare 的 Qt。
- 显示异常时，可在 PowerShell 执行 `$env:PODLABEL_SOFTWARE='1'`，再执行 `& "$CC\CloudCompare.exe"` 尝试软件绘制。
- 更新或卸载时退出 CloudCompare，将 `plugins\Python\Lib\site-packages` 下的 `podlabel_cc` 和对应的 `podlabel_cc-*.dist-info` 两个目录移到程序外备份。更新时重新安装。用户设置和标注目录独立保留。
