import os
"""Folder sessions for PodLabel. Inputs are read-only. Outputs keep the source point order."""
import json, hashlib
from pathlib import Path
import numpy as np
from .model import Model,atomic,read_txt

HOME=Path(os.getenv('PODLABEL_HOME') or Path.home()/'.podlabel')

def read_json(path):
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}

def put_json(path,data):
    atomic(path,lambda f:f.write(json.dumps(data,ensure_ascii=False,indent=2).encode('utf-8')))

def prefs(home=HOME):
    try:return read_json(home/'paths.json')
    except (OSError,ValueError):return {}

def directory(key,home=HOME):
    data=prefs(home)
    for name in (key,'open','save'):
        if data.get(name) and Path(data[name]).is_dir():return Path(data[name])
    return home if home.is_dir() else Path.home()

def remember(home=HOME,**paths):
    data=prefs(home)
    data.update({k:str(v) for k,v in paths.items()})
    try:put_json(home/'paths.json',data)
    except OSError:return False
    return True

def load_plant(path):
    if path.suffix.lower()!='.ply':return Model(*read_txt(path))
    types=dict(float='f4',float32='f4',double='f8',float64='f8',uchar='u1',uint8='u1',
               char='i1',int8='i1',short='i2',int16='i2',ushort='u2',uint16='u2',
               int='i4',int32='i4',uint='u4',uint32='u4')
    fields=[]
    n=0
    fmt=None
    part=None
    with path.open('rb') as f:
        if f.readline().strip()!=b'ply':raise ValueError('PLY 文件头无效')
        for _ in range(512):
            line=f.readline().split()
            if not line:continue
            if line[0]==b'end_header':break
            if line[0]==b'format':fmt=line[1]
            elif line[0]==b'element':
                part=line[1]
                if part==b'vertex':n=int(line[2])
                elif not n and int(line[2]):raise ValueError('PLY 顶点必须排在其他数据之前')
            elif line[0]==b'property' and part==b'vertex':
                fields.append((line[2].decode().lower(),'<'+types[line[1].decode()]))
        else:raise ValueError('缺少 PLY 文件头结束符')
        if not 0<n<=10000000:raise ValueError('请确认是单株点云')
        if fmt==b'binary_little_endian':a=np.fromfile(f,dtype=fields,count=n)
        elif fmt==b'ascii':a=np.loadtxt(f,dtype=fields,max_rows=n,ndmin=1)
        else:raise ValueError('仅支持小端二进制或 ASCII PLY')
    if len(a)!=n:raise ValueError('PLY 顶点数据不完整')
    xyz=np.column_stack([a[k] for k in 'xyz'])
    names=a.dtype.names
    colors=['red','green','blue']
    rgb=None
    if all(k in names for k in colors):
        rgb=np.column_stack([a[k] for k in colors])
        if rgb.dtype.kind=='f' and rgb.max()<=1:rgb=np.rint(255*rgb)
        if not np.isfinite(rgb).all() or rgb.min()<0 or rgb.max()>255:raise ValueError('RGB 无效')
    labels=[k for k in names if k.removeprefix('scalar_') in ('podinstance','classification','instance_id','instance')]
    if len(labels)>1:raise ValueError('多个实例字段，请用单株模式选择来源')
    return Model(xyz,rgb,a[labels[0]] if labels else np.zeros(n,'i'))

def stamp(p):
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None

class Batch:
    def __init__(self,source,out):
        self.source=Path(source).resolve()
        self.out=Path(out).resolve()
        if not self.source.is_dir() or self.source==self.out:
            raise ValueError('请选择有效的输入目录，并单独指定输出目录。')
        self.files=sorted(p for p in self.source.iterdir() if p.is_file()
                          and p.suffix.lower() in ('.ply','.txt','.asc'))
        if not self.files:raise ValueError('当前目录没有可用的 PLY、TXT 或 ASC 单株。')
        if len({p.stem.casefold() for p in self.files})!=len(self.files):
            raise ValueError('有同名不同后缀的输入，请分开放置以免结果重名。')
        self.meta=self.out/'PodLabel.progress.json'
        self.state=read_json(self.meta) or dict(source=str(self.source),done=[],current='')
        if Path(self.state['source'])!=self.source:raise ValueError('此输出目录属于其他工作区，请另选目录。')
        self.done={p.name for p in self.files if p.name in self.state['done'] and self.dest(p).is_file()}
        self.i=next((i for i,p in enumerate(self.files) if p.name==self.state['current'] and p.name not in self.done),
                    next((i for i,p in enumerate(self.files) if p.name not in self.done),0))
        self.goto=None

    def dest(self,p):
        return self.out/(p.stem+'_pods.txt')

    def cut_record(self,key,xyz):
        digest=hashlib.sha256(xyz.tobytes()).hexdigest()
        return self.out/'point_index'/key/(digest+'.npz')

    @property
    def path(self):return self.files[self.i]

    def progress(self,done,current):
        state=dict(source=str(self.source),done=sorted(done),current=self.files[current].name)
        put_json(self.meta,state)
        self.done=set(done)
        self.state=state

    def load(self):
        p=self.path
        model=load_plant(p)
        self.txt=self.dest(p)
        self.signature=stamp(self.txt)
        if self.signature is not None:
            xyz,rgb,ids=read_txt(self.txt)
            if len(xyz)!=len(model.xyz):
                record=self.cut_record(model.key,xyz)
                if not record.exists():raise ValueError('点数不一致，缺少对应的 point_index 删点记录。请核对工作区。')
                saved,mask=model.recover(record,True)
                if not np.array_equal(model.xyz[~mask],xyz):raise ValueError('删点记录与结果不匹配')
                model.deleted[:]=mask
                model.ids[mask]=saved[mask]
            elif not np.array_equal(model.xyz,xyz):
                raise ValueError('已有输出与输入坐标或点序不同，已停止以保护标注。')
            model.ids[~model.deleted]=ids
            model.update()
        self.key=model.key
        self.progress(self.done,self.i)
        return model

    def save(self,m,complete=False):
        if m.key!=self.key or self.dest(self.path)!=self.txt:raise ValueError('当前单株不匹配')
        if stamp(self.txt)!=self.signature:raise ValueError('结果文件已在外部修改，请另存为其他 TXT。')
        # Write index first. A previous TXT still resolves to its own point-order key.
        if m.deleted.any():m.backup(self.cut_record(m.key,m.xyz[~m.deleted]))
        m.export(self.txt)
        self.signature=stamp(self.txt)
        done=self.done-{self.path.name}
        idx=self.i
        if complete:
            done.add(self.path.name)
            n=len(self.files)
            idx=next((j%n for j in range(self.i+1,self.i+n) if self.files[j%n].name not in done),self.i)
        self.progress(done,idx)
        if complete:self.goto=idx if idx!=self.i else -1

def choose(parent):
    from PySide6 import QtWidgets as W
    data=prefs()
    dlg=W.QDialog(parent)
    from .style import sheet,settings
    dlg.setObjectName('picker')
    dlg.setStyleSheet(sheet(settings().get('dark',False)))
    dlg.setWindowTitle('PodLabel  ·  批量工作区')
    dlg.resize(650,205)
    col=W.QVBoxLayout(dlg)
    col.setContentsMargins(22,18,22,18)
    col.setSpacing(12)
    title=W.QLabel('批量工作区')
    title.setObjectName('head')
    col.addWidget(title)
    col.addWidget(W.QLabel('每个文件对应一株。读取当前目录下的 PLY、标注 TXT 或 ASC，不扫描子目录。'))
    def row(name,key):
        h=W.QHBoxLayout()
        col.addLayout(h)
        h.addWidget(W.QLabel(name))
        box=W.QLineEdit(data.get(key,''))
        h.addWidget(box)
        button=W.QPushButton('浏览…')
        h.addWidget(button)
        def browse():
            selected=W.QFileDialog.getExistingDirectory(dlg,name,box.text() or str(directory('open')))
            if selected:
                box.setText(selected)
                if key=='input':output.setText(str(Path(selected)/'PodLabel_TXT'))
        button.clicked.connect(browse)
        return box
    source=row('单株目录','input')
    output=row('结果目录','output')
    col.addWidget(W.QLabel('删除的点不写入 TXT。续标请保留结果目录中的 point_index 文件夹。'))
    go=W.QPushButton('打开工作区  /  继续上次标注')
    go.setObjectName('primary')
    col.addWidget(go)
    def start():
        try:
            if not source.text().strip() or not output.text().strip():raise ValueError('请指定两个目录。')
            dlg.batch=Batch(source.text().strip(),output.text().strip())
            dlg.accept()
        except Exception as ex:W.QMessageBox.warning(dlg,'工作区',str(ex))
    go.clicked.connect(start)
    if dlg.exec():return dlg.batch

def run(parent):
    from PySide6 import QtWidgets as W
    from .editor import Editor
    batch=choose(parent)
    if batch is None:return
    skipped=set()
    while True:
        batch.goto=None
        try:m=batch.load()
        except Exception as ex:
            skipped.add(batch.i)
            remaining=[i%len(batch.files) for i in range(batch.i+1,batch.i+len(batch.files)) if i%len(batch.files) not in skipped and batch.files[i%len(batch.files)].name not in batch.done]
            msg=batch.path.name+'\n'+str(ex)
            if not remaining:
                W.QMessageBox.warning(parent,'无法读取',msg)
                return
            if W.QMessageBox.question(parent,'无法读取',msg+'\n跳过这株？')!=W.QMessageBox.Yes:return
            batch.i=remaining[0]
            continue
        remember(input=batch.source,output=batch.out)
        ed=Editor(m,batch.path.stem,'工作区',batch.save,parent,folder=batch.out,batch=batch)
        try:
            ed.resume()
            ed.exec()
        finally:ed.deleteLater()
        if batch.goto is None:return
        if batch.goto<0:
            W.QMessageBox.information(parent,'批量工作区',f'已完成 {len(batch.done)} 株。结果保存在\n{batch.out}')
            return
        batch.i=batch.goto
