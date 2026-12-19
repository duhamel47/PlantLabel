"""CloudCompare 2.14 PythonRuntime plug-in. Qt bindings loaded on first action."""
import pycc
import sys
from pathlib import Path
__version__='1.6.0'

def setup():
    private = str(Path(__file__).resolve().parent/'runtime')
    if private not in sys.path:
        sys.path.insert(0,private)
    from PySide6 import QtCore, QtWidgets
    if QtCore.qVersion()!='6.8.3':
        raise RuntimeError('此构建需使用 Qt 6.8.3。')
    return QtWidgets

def read_field(cloud,j):
    import numpy as np
    f=cloud.getScalarField(j)
    if f.getOffset()!=0:
        return np.fromiter((f.getValue(i) for i in range(cloud.size())),dtype=float,count=cloud.size())
    return np.asarray(f.toArray()).copy()

def write_field(p,m,name):
    import numpy as np
    if p.size()!=len(m.ids) or not np.array_equal(p.points(),m.xyz):
        raise ValueError('点数、坐标或点序已变动，停止写回。')
    j=p.getScalarFieldIndexByName(name)
    created=j<0
    if created:
        j=p.addScalarField(name)
        if j<0:raise RuntimeError('无法新增标量场')
    f=p.getScalarField(j)
    if f.getOffset()!=0:raise ValueError('标量场有偏移，请使用新的实例字段。')
    old=f.toArray().copy()
    try:
        f.asArray()[:]=m.ids.astype('f')
        f.computeMinAndMax()
        f.setModificationFlag(True)
        if not np.array_equal(f.toArray(),m.ids):raise RuntimeError('写回校验失败')
    except Exception:
        if created:p.deleteScalarField(j)
        else:
            f.asArray()[:]=old
            f.computeMinAndMax()
        raise
    p.setCurrentDisplayedScalarField(j)
    p.showSF(True)
    p.prepareDisplayForRefresh()

def clean_copy(p,m,target):
    import cccorelib, numpy as np
    from .model import Model
    if p.size()!=len(m.ids) or not np.array_equal(p.points(),m.xyz):
        raise ValueError('源点云已变化，停止生成副本。')
    keep=~m.deleted
    ref=cccorelib.ReferenceCloud(p)
    for i in np.flatnonzero(keep):ref.addPointIndex(int(i))
    copy=p.partialClone(ref)
    if copy is None or copy.size()!=int(keep.sum()):raise ValueError('无法克隆选中点云，请另存 TXT')
    copy.setName(str(p.getName())+' · PodLabel 清洗')
    write_field(copy,Model(m.xyz[keep],m.rgb[keep],m.ids[keep]),target)
    return copy

def parent_widget(W):
    candidates=[w for w in W.QApplication.topLevelWidgets() if isinstance(w,W.QMainWindow) and w.isVisible()]
    return max(candidates,key=lambda w:w.width()*w.height(),default=None)

def open_editor(use_txt=False):
    import numpy as np
    from .model import Model,read_txt
    W=setup()
    from .editor import Editor,ask
    cc=pycc.GetInstance()
    parent=parent_widget(W)
    target='Classification'
    if use_txt:
        from .workspace import directory,remember
        path=W.QFileDialog.getOpenFileName(parent,'打开标注 TXT（XYZ RGB 1 ID 或 XYZ 1 0 ID 法向量）',str(directory('open')),'点云 (*.txt *.asc)')[0]
        if not path:return
        xyz,rgb,ids=read_txt(path)
        if rgb is None and not ask(parent,'此 9 列 TXT 只有法向量，没有 RGB。将创建灰色点云并保留实例编号，导出时不含法向量。继续？'):return
        p=pycc.ccPointCloud(*[np.ascontiguousarray(xyz[:,j]) for j in range(3)])
        p.setName(Path(path).stem+' · PodLabel')
        if rgb is not None:p.setColors(rgb)
        m=Model(xyz,rgb,ids)
        remember(open=Path(path).parent)
    else:
        sel=cc.getSelectedEntities()
        if len(sel)!=1 or not isinstance(sel[0],pycc.ccPointCloud):
            W.QMessageBox.information(parent,'豆荚标注','请在左侧 DB 树选中一个点云节点，或使用“打开标注 TXT”。')
            return
        p=sel[0]
        if p.isLocked():raise ValueError('点云已锁定，请先克隆一个可编辑的副本。')
        if p.isShifted():raise ValueError('本版只处理未应用全局平移或缩放的单株点云。')
        names=[p.getScalarField(i).getName() for i in range(p.getNumberOfScalarFields())]
        source=-1
        if names:
            items=[f'{i+1}   {name}' for i,name in enumerate(names)]+['新建空标注（全部为 0）']
            default=next((names.index(k) for k in ('PodInstance','Classification','instance_id','instance') if k in names),len(names))
            chosen,ok=W.QInputDialog.getItem(parent,'续标来源','选实例编号字段。其他标量场保持原样。',items,default,False)
            if not ok:return
            source=items.index(chosen)
            if source==len(names):source=-1
            if source>=0 and names[source] in ('Classification','PodInstance') and p.getScalarField(source).getOffset()==0:
                target=names[source]
            else:
                for candidate in ['Classification','PodInstance']+[f'PodInstance_{j}' for j in range(2,len(names)+3)]:
                    if candidate not in names:
                        target=candidate;break
        labels=read_field(p,source) if source>=0 else np.zeros(p.size(),'i')
        rgb=np.asarray(p.colors()) if p.hasColors() else None
        m=Model(p.points(),rgb,labels)
    added=not use_txt
    def save(m):
        nonlocal added
        if m.deleted.any():
            result=clean_copy(p,m,target)
            cc.addToDB(result,True)
            cc.updateUI()
            cc.redrawAll()
            return
        write_field(p,m,target)
        if not added:
            cc.addToDB(p,True)
            added=True
        cc.updateUI()
        cc.redrawAll()
    editor=Editor(m,p.getName(),target,save,parent)
    editor.resume()
    try:editor.exec()
    finally:editor.deleteLater()

def launch(txt=False):
    import traceback
    try:
        if txt=='batch':
            W=setup()
            from .workspace import run
            run(parent_widget(W))
        else:open_editor(txt)
    except Exception as ex:
        traceback.print_exc()
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.critical(None,'PodLabel',str(ex))

class PodLabel(pycc.PythonPluginInterface):
    def __init__(self):
        super().__init__()
    def getActions(self):
        return [pycc.Action('豆荚标注 · 选中点云',self.edit),pycc.Action('豆荚标注 · 打开标注 TXT',self.load),
                pycc.Action('豆荚标注 · 批量工作区',self.batch)]
    def batch(self,*_):
        launch('batch')
    def edit(self,*_):
        launch()
    def load(self,*_):
        launch(True)
