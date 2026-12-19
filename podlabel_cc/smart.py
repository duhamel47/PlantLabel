"""Smart picking for the PodLabel editor. Only edits the preview selection."""
from PySide6 import QtWidgets as W, QtCore as Q
import numpy as np
from .assist import Surface,Bank,scale_mm

class Assist:
    def __init__(self,ed):
        self.e=ed
        self.m=ed.m
        self.view=ed.v
        self.surface=None
        self.bank=None
        self.radius=24
        self.reset()

    def reset(self):
        self.view.reset_brush()
        self.pos=[]
        self.neg=[]
        self.order=[]
        self.base=None
        self.view.marks=[]
        if self.surface is not None:self.surface.cache.clear()

    def status(self,t):
        self.e.note.setText(t)

    def start(self):
        try:
            self.surface=Surface(self.m.xyz)
            try:
                self.bank=Bank(self.m.xyz,self.e.title)
                self.status(self.bank.message)
            except Exception as ex:
                self.status('预测未加载，仍可几何点选')
                self.e.note.setToolTip(str(ex))
        except Exception as ex:
            self.status('几何模块不可用，可手工圈选')
            self.e.note.setToolTip(str(ex))
        self.e.queue.setEnabled(bool(self.bank and self.bank.items))
        self.e.smart.setEnabled(self.surface is not None)
        self.e.smart.setChecked(self.surface is not None)

    def new_unit(self,unit):
        if self.surface is not None and self.surface.unit!=unit:
            self.surface=Surface(self.m.xyz,unit)
            self.e.clear()
            self.status('已切换坐标单位，重新点选')

    def allowed(self):
        allowed=~self.m.deleted
        if self.view.hide or self.e.protect.isChecked():allowed &= self.m.ids==0
        return allowed

    def queue(self):
        if self.bank is None or not self.bank.items:
            self.status('无模型候选，直接点选荚体');return
        ix=self.bank.next(self.allowed())
        if ix is None:
            self.status('没有更多未标候选');return
        self.e.smart.setChecked(True)
        self.reset()
        pts=self.m.xyz[ix]
        k=ix[np.argmin(np.linalg.norm(pts-pts.mean(0),axis=1))]
        self.pos=[int(k)]
        self.base=np.zeros(len(self.m.ids),bool)
        self.base[ix]=True
        self.preview()
        self.view.fit_selection()

    def pick(self,k,kind):
        if self.surface is None:return
        if k<0:
            self.status('没点到表面，请放大再点');return
        allowed=self.allowed()
        if not allowed[k]:
            self.status('此点已有编号，已保护');return
        if kind=='replace' or not self.pos:
            if kind=='exclude':
                self.status('请先点选一个豆荚');return
            self.reset()
            self.pos=[k]
            ix=self.bank.pick(k,allowed) if self.bank is not None else None
            if ix is not None:
                self.base=np.zeros(len(self.m.ids),bool)
                self.base[ix]=True
        else:
            if k in self.pos+self.neg:return
            if len(self.order)>=24:
                self.status('修正点过多，请用空格切换圈选');return
            neg=kind=='exclude'
            (self.neg if neg else self.pos).append(k)
            self.order.append(neg)
        self.preview()

    def geometry(self):
        if not self.pos:
            self.status('请先点选豆荚');return
        self.base=None
        self.preview()

    def resize(self,delta):
        if not self.pos:return
        self.radius=int(np.clip(self.radius+delta,6,40))
        self.geometry()

    def back(self):
        if self.order:
            (self.neg if self.order.pop() else self.pos).pop()
            self.preview()
        elif self.pos:self.e.clear()

    def preview(self):
        if not self.pos:return
        self.view.marks=[(i,False) for i in self.pos]+[(i,True) for i in self.neg]
        try:
            if self.base is not None and not self.order:
                mask=self.base & self.allowed()
            else:
                mask=self.surface.suggest(self.pos,self.neg,self.allowed(),self.radius,self.base)
            manual=self.view.manual
            self.m.sel[:]=np.where(manual==0,mask,manual>0) & self.allowed()
            text=self.bank.describe() if self.base is not None else f'几何范围 {self.radius} mm'
            if self.order:text+=f' · 修正 {len(self.order)} 次'
            self.status(text)
        except Exception as ex:
            self.m.sel.fill(False)
            self.status(str(ex)[:40])
            self.e.note.setToolTip(str(ex))
        self.view.refresh()
        self.e.selection()
        self.view.setFocus()
