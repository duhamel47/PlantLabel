from pathlib import Path
import numpy as np
from PySide6 import QtWidgets as W, QtGui as G, QtCore as Q
from .view import View,Qt
from .style import sheet,icon,store,dot
from .layout import build
from .smart import Assist
from .workspace import HOME,directory,remember

def ask(parent,text):
    if parent.v.cut_preview is not None:
        dlg=W.QDialog(parent)
        dlg.setObjectName('confirm')
        dlg.setWindowTitle('删除选点')
        col=W.QVBoxLayout(dlg)
        col.setContentsMargins(18,17,18,17)
        col.setSpacing(14)
        title=W.QLabel('删除红色选点？')
        title.setObjectName('head')
        col.addWidget(title)
        details=W.QLabel(text)
        details.setFixedWidth(258)
        details.setWordWrap(True)
        col.addWidget(details)
        row=W.QHBoxLayout();col.addLayout(row)
        cancel=W.QPushButton('取消')
        confirm=W.QPushButton('删除')
        confirm.setObjectName('remove')
        cancel.setDefault(True);confirm.setAutoDefault(False)
        cancel.clicked.connect(dlg.reject);confirm.clicked.connect(dlg.accept)
        row.addWidget(cancel);row.addWidget(confirm)
        dlg.adjustSize()
        dlg.move(parent.mapToGlobal(Q.QPoint(parent.width()-dlg.width()-20,(parent.height()-dlg.height())//2)))
        return bool(dlg.exec())
    return W.QMessageBox.question(parent,'豆荚标注',text,W.QMessageBox.Yes|W.QMessageBox.No,W.QMessageBox.No)==W.QMessageBox.Yes

class Editor(W.QDialog):
    def __init__(self,m,title,target,save,parent=None,folder=None,batch=None):
        super().__init__(parent)
        self.m,self.save,self.title=m,save,title
        self.batch=batch
        self.saved=0
        self.failure=False
        self.folder=Path(folder or HOME)
        self.back=self.folder/'backup'/(m.key+'_'+target+'.npz')
        self.setWindowTitle('PodLabel 1.6.0   /   豆荚标注   /   '+title)
        self.setWindowFlags(self.windowFlags()|Qt.WindowMaximizeButtonHint)
        rect=self.screen().availableGeometry()
        self.resize(min(1260,rect.width()-40),min(810,rect.height()-68))
        self.v=View(m)
        self.assist=Assist(self)
        build(self,target)
        if self.batch:self.update_batch()
        if batch and getattr(batch,'window',None):self.restoreGeometry(batch.window)
        self.finished.connect(self.remember_ui)
        self.v.changed.connect(self.selection)
        self.v.hint.connect(self.note.setText)
        self.v.recompute.connect(self.assist.preview)
        self.v.picked.connect(self.assist.pick)
        for key,func in [('H',self.hide.toggle),('I',self.only.toggle),('F',self.v.fit_selection),('Home',self.v.home),
                         ('Space',self.smart.toggle),('R',lambda:self.set_tool('rect')),('Delete',self.delete_key),('N',self.assist.queue),('G',self.assist.geometry),('B',self.guard.toggle),
                         ('[',lambda:self.assist.resize(-3)),(']',lambda:self.assist.resize(3)),
                         ('Ctrl+Z',self.undo),('Ctrl+Y',lambda:self.undo(True)),('Ctrl+S',self.write),
                         ('Return',self.enter),('Enter',self.enter),('Backspace',self.backpoint)]:
            self.shortcut(key,func)
        self.sync()
        self.assist.start()
        self.switch(self.smart.isChecked())
        self.v.setFocus()

    def shortcut(self,key,func):
        sh=G.QShortcut(G.QKeySequence(key),self)
        sh.setAutoRepeat(False)
        sh.activated.connect(func)

    def remember_ui(self,*args):
        v=self.v
        prefs=dict(dark=v.dark,points=v.brush+1,line=v.line_width,guard=v.guard,
                   original=v.original,radius=v.radius,front=v.front_only)
        if self.batch:
            self.batch.appearance=prefs
            self.batch.window=self.saveGeometry()
        store(prefs)

    def appearance(self,dark):
        self.setStyleSheet(sheet(dark))
        self.dark.setText('浅色' if dark else '深色')
        self.dark.setToolTip('切换到'+self.dark.text()+'外观')
        self.v.set_theme(dark)
        self.tint_icons()

    def tint_icons(self):
        for a,s in self.icons:
            c=('#67b4ff' if self.v.dark else '#0065cc') if a.isChecked() else ('#f0f2f5' if self.v.dark else '#39404c')
            if s=='trash':c='#fa655f'
            if s=='check':c='white'
            a.setIcon(icon(s,c))

    def switch(self,on):
        self.set_tool('smart' if on else 'poly')

    def set_tool(self,kind):
        v=self.v
        v.smart=kind=='smart'
        v.rectangle=kind=='rect'
        if not v.smart:self.assist.reset()
        for a,on in ((self.smart,v.smart),(self.rect,v.rectangle),(self.poly,kind=='poly')):
            with Q.QSignalBlocker(a):a.setChecked(on)
        self.options.setCurrentIndex(0 if v.smart else 1)
        self.mode.setEnabled(not v.smart)
        self.guide.setText(dict(
            smart='左键点选   ·   Shift 拖动补点   ·   Alt 拖动擦除   ·   空格圈选   ·   R 框选',
            poly='左键添加顶点，右键闭合   ·   Shift 加选 / Alt 减选   ·   Del 删除选点',
            rect='左键拖框   ·   Shift 加选 / Alt 减选   ·   Del 删除选点   ·   空格回点选')[kind])
        self.tint_icons()
        v.refresh()
        v.setFocus()

    def keyPressEvent(self,e):
        if e.key() in (Qt.Key_Alt,Qt.Key_Shift):self.v.update()
        super().keyPressEvent(e)

    def keyReleaseEvent(self,e):
        if e.key() in (Qt.Key_Alt,Qt.Key_Shift):self.v.update()
        super().keyReleaseEvent(e)

    def resume(self):
        if self.back.exists():
            try:
                ids,mask=self.m.recover(self.back,True)
                if (not np.array_equal(ids,self.m.ids) or not np.array_equal(mask,self.m.deleted)) and ask(self,f'找到同点序的本地备份（{len(np.unique(ids[(ids>0)&~mask]))} 个实例，已删 {mask.sum():,} 点）。恢复该备份？可撤销。'):
                    self.m.change(np.arange(len(ids)),ids,mask)
                    self.sync()
            except Exception as e:W.QMessageBox.warning(self,'恢复失败',str(e))

    def toggle(self,key,value):
        setattr(self.v,key,value)
        self.v.refresh()

    def protection(self,on):
        self.v.protect=on
        if not on:self.hide.setChecked(False)
        self.assist.reset()
        self.v.refresh()
        self.selection()

    def visibility(self,on):
        self.assist.reset()
        self.v.hide=on
        if on:self.m.sel[self.m.ids>0]=False
        self.v.refresh();self.selection()

    def clear(self):
        self.assist.reset()
        self.m.sel[:]=False;self.only.setChecked(False)
        self.v.refresh();self.selection()

    def enter(self):
        if self.v.vertices:
            self.v.select_polygon()
        else:
            self.num.interpretText()
            self.assign()

    def backpoint(self):
        if self.v.smart:
            self.assist.back();return
        if self.v.vertices:
            self.v.vertices.pop();self.v.update()

    def selection(self):
        sel=self.m.sel
        n=int(sel.sum());k=int(np.count_nonzero(sel & (self.m.ids>0)))
        avail=n-k if self.protect.isChecked() else n
        self.status.setText(f'选中 {n:,} 点   ·   可写 {avail:,} 点')
        self.commit.setEnabled(avail>0)
        self.cut.setEnabled(avail>0)
        self.restore.setEnabled(bool(self.m.deleted.any()))

    def sync(self):
        m=self.m
        self.assist.reset()
        self.stats.setText(f'{len(m.used)} 荚  ·  未标 {m.counts[0]:,}  ·  已删 {m.deleted.sum():,}')
        self.lst.clear()
        for i in m.used:
            item=W.QListWidgetItem(f'#{i:<5}    {m.counts[i]:,} 点'+('   待检查' if m.counts[i]<100 else ''))
            item.setIcon(dot(G.QColor(*map(int,self.v.palette[i%360]))))
            item.setData(Qt.UserRole,int(i))
            if m.counts[i]<100:item.setForeground(G.QColor('#bf5300'))
            self.lst.addItem(item)
        self.lst.scrollToBottom()
        Q.QTimer.singleShot(0,self.lst.scrollToBottom)
        self.num.setValue(m.next_id)
        self.only.setChecked(False)
        self.v.refresh();self.selection()

    def edited(self,msg):
        self.sync()
        try:
            self.m.backup(self.back)
            self.note.setText(msg+'  ·  已备份')
        except Exception as e:
            self.note.setText('备份失败，请手动导出')
            if not self.failure: W.QMessageBox.warning(self,'备份失败',str(e))
            self.failure=True

    def locate(self,item):
        self.assist.reset()
        i=item.data(Qt.UserRole)
        self.hide.setChecked(False)
        self.m.sel[:]=(self.m.ids==i)&~self.m.deleted
        self.num.setValue(i);self.v.fit_selection();self.selection()
        self.note.setText(f'已选 #{i}，可退回未标后重新圈选')

    def assign(self):
        n=self.num.value();m=self.m
        protect=self.protect.isChecked()
        conflict=m.sel & (m.ids!=0) & (m.ids!=n)
        if not protect and conflict.any() and not ask(self,f'将把已有编号的 {conflict.sum()} 个点改为 #{n}，继续？'):return
        if n in m.used and not ask(self,f'#{n} 已有 {m.counts[n]} 点，向该实例补点？'):return
        if m.assign(n,protect):
            self.protect.setChecked(True)
            self.edited(f'已标 #{n}，{m.counts[n]} 点')

    def undo(self,redo=False):
        if self.v.undo_brush(redo):
            self.note.setText('已重做画笔操作' if redo else '已撤销画笔操作')
            return
        if self.m.undo(redo):self.edited('已重做' if redo else '已撤销')

    def delete_key(self):
        if self.num.hasFocus():return
        self.remove_points()

    def remove_points(self):
        m=self.m
        if self.v.vertices or self.v.stroke is not None or self.v.rect_start is not None:
            self.note.setText('请先结束圈选或画笔操作');return
        mask=m.sel&~m.deleted
        if self.protect.isChecked():mask&=m.ids==0
        ix=np.flatnonzero(mask)
        if not len(ix):
            self.note.setText('没有可删除的点，已编号点默认受保护');return
        if len(ix)+m.deleted.sum()==len(m.ids):
            self.note.setText('不能删除全部点，请缩小选区');return
        protected=int(m.sel.sum()-len(ix))
        labels=int((m.ids[ix]>0).sum())
        self.v.cut_preview=mask
        self.v.refresh()
        self.v.repaint()
        try:
            detail=f'将移除 {len(ix):,} 个红色点，剩余 {len(m.ids)-m.deleted.sum()-len(ix):,} 点。'
            if labels:detail+=f'\n其中 {labels:,} 个点已有实例编号。'
            if protected:detail+=f'\n已跳过 {protected:,} 个受保护点。'
            detail+='\n原始点云不变，Ctrl+Z 可撤销。'
            ok=ask(self,detail)
        finally:
            self.v.cut_preview=None
            self.v.refresh()
            self.v.setFocus()
        if ok and m.mark_deleted(ix):self.edited(f'已删除 {len(ix):,} 点')

    def restore_points(self):
        ix=np.flatnonzero(self.m.deleted)
        if not len(ix):return
        if ask(self,f'恢复本株全部 {len(ix):,} 个已删除点和对应编号？当前选区将清空。'):
            if self.m.mark_deleted(ix,False):self.edited(f'已恢复 {len(ix):,} 点')

    def release(self):
        m=self.m
        ix=np.flatnonzero(m.sel & (m.ids>0))
        if not len(ix):
            self.note.setText('请双击编号，或取消隐藏后圈选已标点');return
        if ask(self,f'将选区内 {len(ix)} 个已标点恢复为 0？保留坐标。'):
            m.change(ix,0);self.edited('已退回未标')

    def compact(self):
        if len(self.m.used)+1==self.m.next_id:
            self.note.setText('编号已经连续');return
        if ask(self,'按当前编号升序重排为 1 至实例总数，保留 0 和全部点。继续？') and self.m.compact():
            self.edited('已重编号')

    def export(self):
        import re
        stem=re.sub(r'[^\w.-]+','_',self.title)[:72] or 'Cloud'
        path=W.QFileDialog.getSaveFileName(self,'保存 XYZ RGB 1 ID',str(directory('save')/(stem+'_pods.txt')),'TXT (*.txt)')[0]
        if path:
            try:
                if self.batch:
                    dest=Path(path).resolve()
                    if dest in self.batch.files or dest in [self.batch.dest(p) for p in self.batch.files]:
                        raise ValueError('请勿覆盖工作区原件或进度文件。保存当前进度请用 Ctrl+S。')
                self.m.export(path)
                ok=remember(save=Path(path).parent)
                self.note.setText(('已另存副本' if self.batch else '已导出 TXT，未自动写回 CC') if ok else '已导出，但目录记忆失败')
            except Exception as e: W.QMessageBox.warning(self,'导出失败',str(e))

    def update_batch(self):
        b=self.batch
        last=len(b.done|{b.path.name})==len(b.files)
        self.next_btn.setText('保存并结束' if last else '完成并下一株')
        self.next_btn.setToolTip(('其余植株已完成，保存后结束。浏览已完成的植株请用顶部箭头。' if last else
            '保存当前植株并跳到下一株未完成的植株。')+' Ctrl + Enter')
        self.progress.setText(f'{b.i+1} / {len(b.files)}   ·   完成 {len(b.done)} 株')
        self.plants.clear()
        for p in b.files:
            tag='完成' if p.name in b.done else '草稿' if b.dest(p).is_file() else '待标'
            self.plants.addItem(f'[{tag}]  {p.name}')
        self.plants.setCurrentIndex(b.i)
        self.plants.setToolTip(str(b.txt))

    def pending(self):
        if self.v.vertices or self.v.rect_start is not None or self.m.sel.any() or self.v.stroke is not None:
            self.note.setText('还有选区，请 Enter 确认或 Esc 清空后再切换')
            self.v.setFocus()
            return True
        return False

    def jump(self,index):
        b=self.batch
        self.plants.setCurrentIndex(b.i)
        if index==b.i or self.pending():return
        if self.m.state!=self.saved and not self.write():return
        b.goto=index
        self.accept()

    def complete(self):
        if self.pending():return
        if not len(self.m.used) and not ask(self,'当前没有已标实例，仍确认完成这株？'):return
        try:
            self.batch.save(self.m,True)
            self.saved=self.m.state
            self.accept()
        except Exception as e:W.QMessageBox.critical(self,'保存失败，未切换',str(e))

    def write(self,close=False):
        try:
            if self.batch:
                if self.m.state!=self.saved or not self.batch.txt.exists():self.save(self.m)
                self.saved=self.m.state
                self.update_batch()
                self.note.setText('已保存确认的编号，预选区未写入' if self.m.sel.any() else '已保存工作区 TXT')
                return True
            self.save(self.m)
            self.saved=self.m.state
            self.note.setText('已创建清洗副本，原云不变，请另存 BIN' if self.m.deleted.any() else '已写回 CC 内存，请另存 BIN 文件')
            if close:self.accept()
        except Exception as e:W.QMessageBox.critical(self,'写回失败',str(e))

    def reject(self):
        if self.v.vertices or self.v.rect_start is not None or self.m.sel.any():
            self.clear();return
        if self.saved!=self.m.state:
            if self.batch:
                if not self.write():return
            elif not ask(self,'有更改尚未写回 CC。关闭编辑器并保留已有备份？'):return
        super().reject()
