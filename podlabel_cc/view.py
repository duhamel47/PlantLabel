"""Orthographic annotation view using original point indices throughout."""
import numpy as np
from PySide6 import QtWidgets as W, QtGui as G, QtCore as Q

Qt=Q.Qt
try:
    import os
    if os.getenv('PODLABEL_SOFTWARE')=='1':raise ImportError
    from PySide6.QtOpenGLWidgets import QOpenGLWidget as Canvas
    USE_GL=True
except ImportError:
    Canvas=W.QWidget
    USE_GL=False

class View(Canvas):
    changed=Q.Signal()
    picked=Q.Signal(int,str)
    recompute=Q.Signal()
    hint=Q.Signal(str)
    def __init__(self,m):
        super().__init__()
        self.gpu=None
        self.problem=''
        self.settle=Q.QTimer(self)
        self.settle.setSingleShot(True)
        self.settle.setInterval(95)
        self.settle.timeout.connect(self.update)
        if USE_GL:
            fmt=self.format()
            fmt.setDepthBufferSize(24)
            fmt.setSamples(0)
            self.setFormat(fmt)
        self.setMinimumSize(400,385)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)
        self.m=m
        xyz=m.xyz
        self.points=xyz-(xyz.max(0)+xyz.min(0))*.5
        self.span=max(1e-6,float(np.ptp(xyz,axis=0).max()))
        self.drag=None
        self.vertices=[]
        self.rect_start=None
        self.rectangle=False
        self.front_only=False
        self.cut_preview=None
        self.mouse=Q.QPointF()
        self.hide=True
        self.only=False
        self.original=False
        self.brush=0
        self.line_width=1
        self.mode=0
        self.smart=False
        self.marks=[]
        self.radius=16
        self.guard=False
        self.dab=Q.QTimer(self)
        self.dab.setSingleShot(True)
        self.dab.setInterval(190)
        self.dab.timeout.connect(self.stamp)
        self.unit=10.
        self.protect=True
        self.adding=False
        # -1 and +1 override smart proposals. Zero follows the current proposal.
        self.manual=np.zeros(len(m.ids),'i1')
        self.reset_brush()
        self.palette=np.array([G.QColor.fromHsv((i*137)%360,185,248).getRgb()[:3] for i in range(360)],dtype='u1')
        self.set_theme(False)
        self.home()

    def home(self):
        self.yaw=0.
        self.pitch=0.
        self.zoom=1.
        self.offset=np.zeros(2)
        self.pivot=np.zeros(3,dtype='f')
        self.refresh()

    def refresh(self):
        if self.gpu:self.gpu.dirty=True
        if self.stroke is not None:self.finish_stroke()
        self.vertices.clear()
        self.rect_start=None
        self.buf=None
        self.update()

    def basis(self):
        c,s=np.cos(self.yaw),np.sin(self.yaw)
        a,b=np.cos(self.pitch),np.sin(self.pitch)
        return np.array([[c,s,0],[s*b,-c*b,-a],[-s*a,c*a,-b]],dtype='f')

    def project(self):
        mat=self.basis()
        # elementwise operations avoid heavyweight BLAS threads inside Qt
        v=[self.points[:,0]*r[0]+self.points[:,1]*r[1]+self.points[:,2]*r[2]-np.dot(self.pivot,r) for r in mat]
        return v

    def fit_selection(self):
        if not self.m.sel.any():return
        self.pivot=self.points[self.m.sel].mean(0,dtype='d').astype('f')
        x,y,_=self.project()
        xy=np.array([x[self.m.sel],y[self.m.sel]])
        wh=np.array([self.width(),self.height()])
        scale=float(np.min(.76*wh/np.maximum(2*np.abs(xy).max(1),self.span/120)))
        self.zoom=min(120,scale*self.span/(.91*min(wh)))
        self.offset=np.zeros(2)
        self.refresh()

    def physical_size(self):
        d=self.devicePixelRatioF()
        return Q.QSize(max(1,int(self.width()*d+.5)),max(1,int(self.height()*d+.5)))

    def point_colors(self,ids):
        colors=self.m.rgb[ids].copy()
        if not self.original:
            label=self.m.ids[ids]
            colors[label>0]=self.palette[label[label>0]%360]
        colors[self.m.sel[ids]]=self.accent
        if self.cut_preview is not None:colors[self.cut_preview[ids]]=(255,65,62)
        return colors

    def render(self):
        # Build a frozen full-resolution pick surface only when annotating.
        size=self.physical_size()
        w,h=size.width(),size.height()
        self.rx,self.ry=w/self.width(),h/self.height()
        x,y,z=self.project()
        scale=self.zoom*.91*min(self.width(),self.height())/self.span
        self.z,self.scale=z,scale*self.rx
        fx=x*scale+self.width()*.5+self.offset[0]
        fy=y*scale+self.height()*.5+self.offset[1]
        self.px=np.floor(fx).astype('i')
        self.py=np.floor(fy).astype('i')
        visible=(self.px>=0)&(self.px<self.width())&(self.py>=0)&(self.py<self.height())
        m=self.m
        visible &= ~m.deleted
        if self.hide:visible&=(m.ids==0)
        if self.only and m.sel.any():visible&=m.sel
        self.visible=ix=np.flatnonzero(visible)
        self.owner=None
        if self.gpu and self.isValid():
            active=G.QOpenGLContext.currentContext()==self.context()
            if not active:self.makeCurrent()
            try:self.owner=self.gpu.owners(self,size)
            except Exception as ex:self.gl_error(ex)
            finally:
                if not active:self.doneCurrent()
        if self.owner is None:
            # Software fallback with square pixel footprints.
            self.owner=np.full((h,w),-1,'i')
            order=ix[np.argsort(z[ix],kind='stable')]
            px=np.floor(fx[order]*self.rx+.5*(self.brush%2)).astype('i')
            py=np.floor(fy[order]*self.ry+.5*(self.brush%2)).astype('i')
            depth=np.full((h,w),-np.inf,'f')
            for i in range(self.brush+1):
                for j in range(self.brush+1):
                    xx=px+i-(self.brush+1)//2
                    yy=py+j-(self.brush+1)//2
                    good=(xx>=0)&(yy>=0)&(xx<w)&(yy<h)
                    xx,yy,cand=xx[good],yy[good],order[good]
                    closer=z[cand]>=depth[yy,xx]
                    xx,yy,cand=xx[closer],yy[closer],cand[closer]
                    depth[yy,xx]=z[cand]
                    self.owner[yy,xx]=cand
        if self.guard:
            depth=np.full((h,w),-np.inf,'f')
            ink=self.owner>=0
            depth[ink]=z[self.owner[ink]]
            self.filter_gaps(depth)
        ink=self.owner>=0
        self.buf=np.empty((h,w,3),'u1')
        self.buf[:]=self.bg
        self.buf[ink]=self.point_colors(self.owner[ink])
        self.bind_image()

    def bind_image(self):
        # NumPy edits are invisible to Qt's OpenGL texture cache. Give the
        # updated pixels a fresh image key once per painted frame, without
        # copying the buffer or recomputing the frozen pick surface.
        h,w=self.buf.shape[:2]
        self.img=G.QImage(self.buf.data,w,h,w*3,G.QImage.Format_RGB888)
        self.img.setDevicePixelRatio(self.devicePixelRatioF())
        self.image_dirty=False

    def initializeGL(self):
        try:
            from .points_gl import PointsGL
            self.gpu=PointsGL(self)
            self.context().aboutToBeDestroyed.connect(self.release_gl)
            self.buf=None
        except Exception as ex:self.gl_error(ex)

    def gl_error(self,ex):
        import traceback
        self.problem=traceback.format_exc()
        self.gpu=None
        self.setToolTip('软件绘制 · '+str(ex)[:180])

    def release_gl(self):
        if self.gpu:
            self.makeCurrent()
            self.gpu.close()
            self.gpu=None
            self.doneCurrent()

    def move_camera(self):
        self.vertices.clear()
        self.buf=None
        if self.guard:self.settle.start()
        self.update()

    def set_theme(self,dark):
        self.dark=dark
        self.bg=(16,27,39) if dark else (255,255,255)
        self.accent=(55,255,219) if dark else (0,149,151)
        self.refresh()

    def resizeEvent(self,e):
        super().resizeEvent(e)
        self.refresh()

    def leaveEvent(self,e):
        self.update()
        super().leaveEvent(e)

    def paintGL(self):
        fast=self.gpu and self.buf is None and (not self.guard or self.settle.isActive())
        if fast:
            try:self.gpu.draw(self,self.physical_size())
            except Exception as ex:
                self.gl_error(ex)
                fast=False
        if not fast and (self.buf is None or self.img.size()!=self.physical_size()):self.render()
        if not fast and self.image_dirty:self.bind_image()
        p=G.QPainter(self)
        if not fast:p.drawImage(0,0,self.img)
        self.overlay(p)
        p.end()

    if not USE_GL:
        def paintEvent(self,event):
            self.paintGL()

    def overlay(self,p):
        p.setRenderHint(G.QPainter.Antialiasing)
        p.setPen(G.QColor('#b6cddb' if self.dark else '#445765'))
        p.setFont(G.QFont('Microsoft YaHei UI',9))
        p.drawText(16,25,'正交   ·   '+format(self.zoom,'.1f')+'×     '+('仅看选区' if self.only and self.m.sel.any() else '隐藏已标' if self.hide else '全部点')+('   ·   缝隙保护' if self.guard else '')+('    ·   '+('仅可见面' if self.front_only else '贯穿') if not self.smart else ''))
        if self.smart and self.marks:
            scale=self.zoom*.91*min(self.width(),self.height())/self.span
            mat=self.basis()
            for idx,neg in self.marks:
                xy=(mat[:2]@(self.points[idx]-self.pivot))*scale+self.offset
                x,y=int(xy[0]+self.width()*.5),int(xy[1]+self.height()*.5)
                p.setPen(G.QPen(G.QColor('#fff'),1.5))
                p.setBrush(G.QColor('#d84935' if neg else '#00716e'))
                p.drawEllipse(Q.QPoint(x,y),7,7)
                p.drawLine(x-3,y,x+3,y)
                if not neg:p.drawLine(x,y-3,x,y+3)
        if self.rect_start is not None:
            p.setPen(G.QPen(G.QColor('#4ba6ff' if self.dark else '#0071e3'),self.line_width))
            p.setBrush(G.QColor(10,132,255,32))
            p.drawRect(Q.QRectF(self.rect_start,self.mouse).normalized())
        elif self.vertices:
            p.setPen(G.QPen(G.QColor('#fbd16a' if self.dark else '#bd5200'),self.line_width))
            p.setBrush(G.QColor(255,205,80,34))
            p.drawPolygon(G.QPolygonF(self.vertices+[self.mouse]))
        mods=W.QApplication.keyboardModifiers()
        if self.stroke is not None or (not self.rectangle and mods & (Qt.AltModifier|Qt.ShiftModifier) and self.underMouse() and not self.vertices):
            add=self.adding if self.stroke is not None else not (mods & Qt.AltModifier)
            color=G.QColor(('#37ffdb' if self.dark else '#008083') if add else '#ed5228')
            p.setPen(G.QPen(color,self.line_width))
            color.setAlpha(50)
            p.setBrush(color)
            p.drawEllipse(self.mouse,self.radius,self.radius)
            p.drawLine(self.mouse-Q.QPointF(4,0),self.mouse+Q.QPointF(4,0))
            if add:p.drawLine(self.mouse-Q.QPointF(0,4),self.mouse+Q.QPointF(0,4))

    def reset_brush(self):
        self.dab.stop()
        self.touched=[]
        self.stroke=None
        self.samples=None
        self.strokes=[]
        self.redos=[]
        self.manual.fill(0)

    def filter_gaps(self,depth):
        # Occlusion needs support on both sides. One nearer edge shouldn't
        # mask an entire sloping tip. Apply the same test to display and input.
        try:
            from scipy.ndimage import maximum_filter
        except ImportError:
            return
        r=min(18,max(1,round(.9*self.scale/self.unit)))
        near=maximum_filter(depth,size=r+1,mode='constant',cval=-np.inf)
        # Sample opposite quadrants of a square around each occupied pixel.
        y,x=np.where(self.owner>=0)
        pad=np.pad(near,r,constant_values=-np.inf)
        lo=r-r//2
        hi=lo+r
        limit=depth[y,x]+1.5/self.unit
        blocked=((pad[y+lo,x+lo]>limit)&(pad[y+hi,x+hi]>limit)) | (
                 (pad[y+lo,x+hi]>limit)&(pad[y+hi,x+lo]>limit))
        self.owner[y[blocked],x[blocked]]=-1

    def front_buffer(self):
        # The renderer replaces this array rather than mutating it on selection changes.
        if self.buf is None or self.img.size()!=self.physical_size():self.render()
        return self.owner

    def stamp(self):
        if self.stroke is not None and self.samples is None:
            self.sweep(self.mouse,True)

    def sweep(self,pos,force=False):
        a=self.stroke
        delta=pos-a
        dx,dy=delta.x(),delta.y()
        length2=dx*dx+dy*dy
        if self.samples is None:
            if not force and length2<1:return
            self.dab.stop()
            self.samples=self.front_buffer()
            self.touched=[]
            self.saw=self.locked=False
            self.npainted=0
        self.stroke=pos
        a=Q.QPointF(a.x()*self.rx,a.y()*self.ry)
        pos=Q.QPointF(pos.x()*self.rx,pos.y()*self.ry)
        dx,dy=pos.x()-a.x(),pos.y()-a.y()
        length2=dx*dx+dy*dy
        r=int(round(self.radius*self.rx))
        h,w=self.samples.shape
        x0=max(0,int(min(a.x(),pos.x()))-r)
        y0=max(0,int(min(a.y(),pos.y()))-r)
        x1=min(w,int(max(a.x(),pos.x()))+r+1)
        y1=min(h,int(max(a.y(),pos.y()))+r+1)
        if x0>=x1 or y0>=y1:return
        y,x=np.ogrid[y0:y1,x0:x1]
        x=x-a.x();y=y-a.y()
        t=np.clip((x*dx+y*dy)/max(1.e-8,length2),0,1)
        patch=self.samples[y0:y1,x0:x1]
        hit=np.unique(patch[(patch>=0)&((x-dx*t)**2+(y-dy*t)**2<=r*r)])
        if len(hit):self.saw=True
        hit=hit[self.m.sel[hit]!=self.adding]
        if self.adding and self.protect:
            if np.any(self.m.ids[hit]!=0):self.locked=True
            hit=hit[self.m.ids[hit]==0]
        if len(hit):
            self.touched.append((hit,self.manual[hit]))
            self.m.sel[hit]=self.adding
            self.manual[hit]=1 if self.adding else -1
            # Repaint just the touched pixels without exposing the next layer.
            sl=np.s_[max(0,y0-4):y1+4,max(0,x0-4):x1+4]
            ids=self.owner[sl]
            mask=(ids>=0)&(self.manual[ids]!=0)
            ix=ids[mask]
            self.buf[sl][mask]=self.point_colors(ix)
            self.image_dirty=True
            if self.gpu:self.gpu.dirty=True
            self.npainted+=len(hit)
            self.hint.emit(('补选中   + ' if self.adding else '擦除中   − ')+f'{self.npainted:,} 点')
            self.changed.emit()
        self.update()

    def finish_stroke(self):
        self.dab.stop()
        if self.samples is not None and self.touched:
            ix,before=map(np.concatenate,zip(*self.touched))
            self.strokes.append((ix,before,self.adding))
            self.hint.emit(('已补选 ' if self.adding else '已擦除 ')+f'{len(ix):,} 点 · Ctrl+Z 撤销')
            self.redos.clear()
            if self.only:self.buf=None
        elif self.samples is not None:
            if self.adding and self.only and self.m.sel.any():
                msg='按 I 退出“仅看选区”再补点'
            elif self.locked:msg='笔下已有编号的点受防覆盖保护'
            elif not self.saw:msg='笔下没有可见点，试着放大画笔或旋转视角'
            elif self.adding:msg='笔下可见点都已选中，换个角度检查背面'
            else:msg='笔下没有青色选区，补点请用 Shift'
            self.hint.emit(msg)
        self.touched=[]
        self.stroke=None
        self.samples=None
        self.update()

    def undo_brush(self,redo):
        if self.stroke is not None:self.finish_stroke()
        src,dst=(self.redos,self.strokes) if redo else (self.strokes,self.redos)
        if not src:return False
        ix,before,add=src.pop()
        dst.append((ix,before,add))
        self.manual[ix]=(1 if add else -1) if redo else before
        if self.smart and self.marks:
            self.recompute.emit()
        else:
            self.m.sel[ix]=add if redo else not add
            self.refresh()
            self.changed.emit()
        return True

    def select_polygon(self,mod=Qt.NoModifier):
        if len(self.vertices)<3:return
        if self.buf is None:self.render()
        img=G.QImage(self.width(),self.height(),G.QImage.Format_Grayscale8)
        img.fill(0)
        pen=G.QPainter(img)
        pen.setPen(Qt.NoPen)
        pen.setBrush(Qt.white)
        pen.drawPolygon(G.QPolygonF(self.vertices))
        pen.end()
        pixels=np.frombuffer(img.constBits(),dtype='u1').reshape(self.height(),img.bytesPerLine())
        if self.front_only:
            y,x=np.nonzero(self.owner>=0)
            hit=pixels[np.minimum((y/self.ry).astype(int),self.height()-1),
                       np.minimum((x/self.rx).astype(int),self.width()-1)]>0
            inside=np.unique(self.owner[y[hit],x[hit]])
        else:
            ix=self.visible
            inside=ix[pixels[self.py[ix],self.px[ix]]>0]
        self.reset_brush()
        sel=self.m.sel
        mode=2 if mod & Qt.AltModifier else 1 if mod & Qt.ShiftModifier else self.mode
        if mode==2:sel[inside]=False
        elif mode==1:sel[inside]=True
        elif sel.any() and mode==0:
            prev=sel[inside].copy()
            sel.fill(False)
            sel[inside]=prev
        else:
            sel.fill(False)
            sel[inside]=True
        self.refresh()
        self.changed.emit()
        self.hint.emit(('可见面' if self.front_only else '贯穿')+f' · 已选 {int(sel.sum()):,} 点')

    def pick_point(self,pos,kind):
        if self.buf is None:self.render()
        x,y=int(pos.x()*self.rx),int(pos.y()*self.ry)
        r=round(6*self.rx)
        x0,y0=max(0,x-r),max(0,y-r)
        patch=self.owner[y0:y+r+1,x0:x+r+1]
        yy,xx=np.where(patch>=0)
        k=-1
        if len(xx):
            j=np.argmin((xx+x0-x)**2+(yy+y0-y)**2)
            k=int(patch[yy[j],xx[j]])
        self.picked.emit(k,kind)

    def mousePressEvent(self,e):
        self.setFocus()
        self.mouse=e.position()
        if self.stroke is not None:return
        if self.rect_start is not None:
            self.rect_start=None
            self.update()
            return
        if e.button()==Qt.LeftButton:
            if self.rectangle:
                self.rect_start=Q.QPointF(self.mouse)
                self.rect_mod=e.modifiers()
                self.update()
                return
            if e.modifiers() & (Qt.AltModifier|Qt.ShiftModifier) and not self.vertices and not self.drag:
                self.adding=not (e.modifiers() & Qt.AltModifier)
                self.stroke=self.mouse
                self.dab.start()
                self.hint.emit('补点 · 左拖或按住不动' if self.adding else '擦除 · 左拖或按住不动')
                self.update()
                return
            if self.smart:
                self.pick_point(self.mouse,'include' if e.modifiers() & Qt.ShiftModifier else 'replace')
                return
            self.vertices.append(e.position())
            self.update()
        elif e.button()==Qt.RightButton and self.vertices:
            if len(self.vertices)>2:self.select_polygon(e.modifiers())
            else:
                self.vertices.clear()
                self.update()
        elif not self.vertices:
            self.drag=(e.button(),e.position())

    def mouseMoveEvent(self,e):
        self.mouse=e.position()
        if self.rect_start is not None:
            self.update()
            return
        if self.stroke is not None:
            self.sweep(self.mouse)
            return
        if self.drag:
            button,last=self.drag
            d=e.position()-last
            self.drag=(button,e.position())
            if button==Qt.RightButton:
                self.yaw+=d.x()*.009
                self.pitch+=d.y()*.009
            else:self.offset+=np.array([d.x(),d.y()])
            self.move_camera()
        elif self.vertices or e.modifiers() & (Qt.AltModifier|Qt.ShiftModifier):self.update()

    def mouseReleaseEvent(self,e):
        if self.rect_start is not None and e.button()==Qt.LeftButton:
            box=Q.QRectF(self.rect_start,e.position()).normalized()
            self.rect_start=None
            if box.width()>=2 and box.height()>=2:
                self.vertices=[box.topLeft(),box.topRight(),box.bottomRight(),box.bottomLeft()]
                self.select_polygon(self.rect_mod)
            else:self.update()
            return
        if self.stroke is not None and e.button()==Qt.LeftButton:
            self.sweep(e.position())
            click=self.samples is None
            start=self.stroke
            self.finish_stroke()
            if click:
                if self.smart:self.pick_point(start,'include' if self.adding else 'exclude')
                else:self.vertices.append(start)
            return
        self.drag=None

    def wheelEvent(self,e):
        if self.vertices or self.stroke is not None or self.rect_start is not None:return
        if not self.rectangle and e.modifiers() & (Qt.AltModifier|Qt.ShiftModifier):
            self.radius=int(np.clip(self.radius+np.sign(e.angleDelta().y())*3,3,90))
            self.mouse=e.position()
            self.update()
            return
        z=np.clip(self.zoom*1.17**(e.angleDelta().y()/120),.15,120)
        origin=np.array([e.position().x()-self.width()/2,e.position().y()-self.height()/2])
        self.offset=origin+(self.offset-origin)*z/self.zoom
        self.zoom=z
        self.move_camera()
