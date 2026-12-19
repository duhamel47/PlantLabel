"""PodLabel data model. All row indices refer to the original cloud."""
from pathlib import Path
import os, hashlib, tempfile
import numpy as np

MAX_ID = 999999

def valid_ids(values, n):
    x = np.asarray(values, dtype=float)
    if x.shape != (n,) or np.isinf(x).any():
        raise ValueError("实例字段长度错误或包含无穷值。")
    x = np.where(np.isnan(x), 0, x)
    if np.any((x < 0) | (x > MAX_ID) | (x != np.floor(x))):
        raise ValueError("实例编号必须是 0 到 999999 的整数。请确认选中的是实例字段。")
    return x.astype(np.int32)

def read_txt(path):
    a = np.loadtxt(path, ndmin=2, encoding="utf-8-sig", comments=("#", "//"))
    if a.shape[1] == 8:
        # XYZ RGB 1 ID
        if not (a[:, 6] == 1).all():
            raise ValueError("第 7 列不是常量 1，请从 CloudCompare 导入后手动选择标量场。")
        rgb, field = a[:,3:6], a[:,7]
    elif a.shape[1] == 9 and (a[:,3] == 1).all() and (a[:,4] == 0).all() and np.allclose(np.linalg.norm(a[:,6:9],axis=1),1,atol=.002):
        # CloudCompare export: XYZ 1 0 ID Nx Ny Nz. No RGB.
        rgb, field = None, a[:,5]
    else:
        raise ValueError("仅直接读取本项目 XYZ RGB 1 ID 或 XYZ 1 0 ID Nx Ny Nz。其他格式请先在 CC 打开。")
    if rgb is not None:
        if not np.isfinite(rgb).all() or rgb.min()<0 or rgb.max()>255:
            raise ValueError("RGB 超出范围。")
        rgb = np.rint(rgb * (255 if rgb.max()<=1 else 1)).astype('u1')
    return a[:,:3].astype('f'),rgb,valid_ids(field,len(a))

def atomic(path, writer):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix='.tmp')
    try:
        with tmp:
            writer(tmp)
        os.replace(tmp.name,path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)

class Model:
    def __init__(self, xyz, rgb, labels):
        self.xyz = np.array(xyz,dtype='f',order='C',copy=True)
        n = len(self.xyz)
        if not n or self.xyz.shape!=(n,3) or not np.isfinite(self.xyz).all():
            raise ValueError("点云为空或坐标无效。")
        self.key = hashlib.sha256(self.xyz.tobytes()).hexdigest()
        self.color = rgb is not None
        self.rgb = np.array(rgb[:,:3],dtype='u1',copy=True) if self.color else np.full((n,3),185,'u1')
        if self.rgb.shape!=(n,3):
            raise ValueError("颜色表与点数不符。")
        self.ids = valid_ids(labels,n)
        self.deleted = np.zeros(n,bool)
        self.sel = np.zeros(n,bool)
        self.undo_stack, self.redo_stack = [], []
        self.state = self.revision = 0
        self.update()

    def update(self):
        self.counts=np.bincount(self.ids[~self.deleted],minlength=1)
        self.used=np.flatnonzero(self.counts)
        self.used=self.used[self.used>0]
        self.next_id=int(self.ids.max())+1

    def change(self, rows, values, deleted=None):
        rows=np.asarray(rows)
        dest=np.broadcast_to(values,rows.shape)
        if len(rows)==0 or np.any((dest<0)|(dest>MAX_ID)):
            return False
        old_mask=self.deleted[rows]
        mask=old_mask if deleted is None else np.broadcast_to(deleted,rows.shape).astype(bool)
        if self.deleted.sum()-old_mask.sum()+mask.sum()>=len(self.ids):return False
        changed=(self.ids[rows]!=dest)|(old_mask!=mask)
        if not changed.any():
            return False
        ix=rows[changed]
        self.revision+=1
        event=(ix,self.ids[ix].copy(),dest[changed].astype('i'),self.state,self.revision,
               old_mask[changed],mask[changed])
        self.undo_stack.append(event)
        self.undo_stack=self.undo_stack[-50:]
        self.redo_stack.clear()
        self.apply(event,True)
        return True

    def apply(self,event,forward):
        ix,before,after,old,new,mask0,mask1=event
        self.ids[ix]=after if forward else before
        self.deleted[ix]=mask1 if forward else mask0
        self.state=new if forward else old
        self.sel[:]=False
        self.update()

    def undo(self,redo=False):
        a,b=(self.redo_stack,self.undo_stack) if redo else (self.undo_stack,self.redo_stack)
        if a:
            ev=a.pop()
            b.append(ev)
            self.apply(ev,redo)
            return True
        return False

    def assign(self,value,protect=True):
        mask=self.sel & (self.ids==0) if protect else self.sel
        return self.change(np.flatnonzero(mask & ~self.deleted),value)

    def mark_deleted(self,ix,deleted=True):
        return self.change(ix,self.ids[ix],deleted)

    def compact(self):
        ix=np.flatnonzero(self.ids)
        order=np.r_[self.used,np.setdiff1d(np.unique(self.ids[ix]),self.used)]
        mapping=np.zeros(self.next_id,'i')
        mapping[order]=np.arange(1,len(order)+1)
        return self.change(ix,mapping[self.ids[ix]])

    def backup(self,path):
        atomic(path,lambda f:np.savez_compressed(f,sha=self.key,ids=self.ids,deleted=self.deleted))

    def recover(self,path,with_mask=False):
        with np.load(path,allow_pickle=False) as a:
            if a['sha'].item()!=self.key:
                raise ValueError("备份与当前点云坐标或点序不一致。")
            ids=valid_ids(a['ids'],len(self.ids))
            mask=a['deleted'] if 'deleted' in a else np.zeros_like(self.deleted)
            if mask.dtype!=bool or mask.shape!=ids.shape or mask.all():raise ValueError('无效删点记录')
            return (ids,mask) if with_mask else ids

    def export(self,path):
        # 9 significant digits round-trip float32. Keep original point order.
        data=np.column_stack((self.xyz.astype('d'),self.rgb/255.,np.ones(len(self.ids)),self.ids))
        atomic(path,lambda f:np.savetxt(f,data[~self.deleted],fmt='%.9g %.9g %.9g %.6f %.6f %.6f %d %d'))
