"""Editor controls. Geometry and annotations remain in View and Model."""
from PySide6 import QtCore as Q, QtWidgets as W
from .style import settings,icon,Switch,Menu,Number,PickButton
from .model import MAX_ID
from .assist import scale_mm
Qt=Q.Qt

def build(e,target):
    m,v,b=e.m,e.v,e.batch
    pref=settings()
    if b:pref=getattr(b,'appearance',pref)
    def size(k,default,a=1,z=5):
        n=pref.get(k,default)
        return max(a,min(z,n)) if type(n)==int else default
    v.brush=size('points',1)-1
    v.line_width=size('line',1)
    v.radius=size('radius',16,3,90)
    e.setObjectName('editor')
    e.icons=[]
    def row(parent,gap=7):
        h=W.QHBoxLayout();h.setSpacing(gap);parent.addLayout(h);return h
    def box(parent,name,margin=8,vertical=False,stretch=0):
        f=W.QFrame();f.setObjectName(name)
        parent.addWidget(f,stretch)
        layout=W.QVBoxLayout(f) if vertical else W.QHBoxLayout(f)
        layout.setContentsMargins(margin,margin,margin,margin)
        layout.setSpacing(7)
        return layout
    def label(parent,text,obj=''):
        a=W.QLabel(text);a.setObjectName(obj);parent.addWidget(a);return a
    def btn(h,text,fn=None,style='',symbol=None,tip=''):
        a=PickButton(text) if symbol=='pick' else W.QPushButton(text)
        a.setAutoDefault(False);a.setObjectName(style)
        if fn:a.clicked.connect(lambda checked=False:fn())
        if tip:a.setToolTip(tip)
        if symbol:e.icons.append((a,symbol))
        h.addWidget(a)
        return a
    def check(h,text,state,fn):
        a=Switch(text);a.setChecked(state);a.toggled.connect(fn);h.addWidget(a);return a
    def line(c):
        x=W.QFrame();x.setObjectName('separator');x.setFixedHeight(1);c.addWidget(x)
    def small(h,text,fn,tip=''):
        a=btn(h,text,fn,tip=tip)
        a.setFixedWidth(27)
        a.setStyleSheet('padding:2px 0;font-size:16px')
        return a
    root=W.QVBoxLayout(e);root.setContentsMargins(14,10,14,13);root.setSpacing(10)
    nav=row(root,9)
    label(nav,'').setPixmap(icon('logo','').pixmap(34,34))
    label(nav,'PodLabel','brand')
    nav.addSpacing(10)
    if b:
        e.plants=Menu()
        e.plants.setMinimumContentsLength(9)
        e.plants.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        nav.addWidget(e.plants,1)
        e.plants.activated.connect(e.jump)
        for step,name in [(-1,'prev'),(1,'next')]:
            a=btn(nav,'',lambda k=step:e.jump(b.i+k),symbol=name,tip=('上一株' if step<0 else '下一株')+' · 只保存草稿')
            a.setEnabled(0<=b.i+step<len(b.files));a.setFixedWidth(32)
        e.progress=label(nav,'','muted')
    else:
        field=label(nav,e.title,'muted')
        field.setMinimumWidth(40);field.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Preferred)
        field.setToolTip(e.title);nav.setStretchFactor(field,1)
    nav.addStretch() if not b else nav.addSpacing(12)
    e.dark=btn(nav,'深色',symbol='theme',tip='切换深浅外观，自动记住选择')
    e.dark.setCheckable(True)
    e.dark.setChecked(bool(pref.get('dark',False)))
    e.dark.toggled.connect(e.appearance)
    btn(nav,'另存 TXT',e.export)
    btn(nav,'保存草稿' if b else '写回 CC',e.write,tip='Ctrl + S')
    if b:
        e.next_btn=btn(nav,'完成并下一株',e.complete,'primary','check','Ctrl + Enter  ·  '+str(b.txt))
        for key in ('Ctrl+Return','Ctrl+Enter'):e.shortcut(key,e.complete)
    else:btn(nav,'写回并关闭',lambda:e.write(True),'primary','check')
    body=row(root,12);root.setStretchFactor(body,1)
    left=box(body,'bar',9,True,1)
    bar=row(left,7)
    pair=box(bar,'segment',3);pair.setSpacing(1)
    e.smart=btn(pair,'点选',style='tool',symbol='pick',tip='智能点选 · 空格切换')
    e.poly=btn(pair,'圈选',lambda:e.set_tool('poly'),'tool','poly','逐点绘制多边形，右键闭合')
    e.rect=btn(pair,'框选',lambda:e.set_tool('rect'),'tool','box','R · 左键拖出矩形')
    for a in (e.smart,e.poly,e.rect):a.setCheckable(True)
    e.smart.toggled.connect(e.switch)
    bar.addStretch()
    e.options=W.QStackedWidget();bar.addWidget(e.options)
    def page():
        w=W.QWidget();e.options.addWidget(w)
        h=W.QHBoxLayout(w);h.setContentsMargins(0,0,0,0);h.setSpacing(6);return h
    h=page();h.addStretch()
    e.queue=btn(h,'下一候选  N',e.assist.queue,tip='依次查看未标候选')
    btn(h,'几何  G',e.assist.geometry,tip='改用局部表面距离')
    small(h,'−',lambda:e.assist.resize(-3),'缩小几何范围  [')
    small(h,'+',lambda:e.assist.resize(3),'扩大几何范围  ]')
    h=page();h.addStretch()
    e.mode=Menu();e.mode.addItems(['多视角取交集','加选','减选','替换选区'])
    e.mode.currentIndexChanged.connect(lambda i:setattr(v,'mode',i))
    h.addWidget(e.mode)
    e.front=check(h,'仅可见面',False,lambda on:e.toggle('front_only',on))
    e.front.setChecked(bool(pref.get('front',False)))
    e.front.setToolTip('关闭时贯穿投影范围内的前后层，开启时只选屏幕可见点')
    left.addWidget(v,1)
    e.guide=label(left,'','guide');e.guide.setWordWrap(True)
    line(left)
    display=row(left,5)
    def adjust(name,attr,offset):
        label(display,name,'muted')
        value=W.QLabel(f'{getattr(v,attr)+offset} px');value.setAlignment(Qt.AlignCenter)
        value.setFixedWidth(35)
        def step(delta):
            n=min(5,max(1,getattr(v,attr)+offset+delta))
            value.setText(f'{n} px')
            setattr(v,attr,n-offset)
            if attr=='brush':v.refresh()
            else:v.update()
            v.setFocus()
        minus=small(display,'−',lambda:step(-1))
        display.addWidget(value)
        plus=small(display,'+',lambda:step(1))
        display.addSpacing(9)
        return minus,plus
    e.point_buttons=adjust('点径','brush',1)
    e.line_buttons=adjust('线宽','line_width',0)
    display.addStretch()
    e.guard=check(display,'缝隙保护',False,lambda on:e.toggle('guard',on))
    e.guard.setToolTip('B · 抑制前景缝隙内的后层点')
    e.guard.setChecked(bool(pref.get('guard',False)))
    e.unit=Menu();e.unit.addItems(['mm','cm','m'])
    v.unit=scale_mm(m.xyz)
    e.unit.setCurrentIndex([1,10,1000].index(v.unit))
    e.unit.currentIndexChanged.connect(lambda i:setattr(v,'unit',[1,10,1000][i]))
    e.unit.currentIndexChanged.connect(lambda i:e.assist.new_unit([1,10,1000][i]))
    e.unit.setToolTip('当前坐标单位');display.addWidget(e.unit)
    btn(display,'复位',v.home,tip='Home')
    btn(display,'聚焦',v.fit_selection,tip='F · 放大选区')
    col=box(body,'panel',14,True)
    col.parentWidget().setFixedWidth(292)
    h=row(col)
    label(h,'豆荚标注','head');h.addStretch()
    label(h,target,'muted')
    e.stats=label(col,'','muted')
    h=row(col)
    e.hide=check(h,'隐藏已标  H',True,e.visibility)
    e.protect=check(h,'保护已标',True,e.protection)
    e.protect.setToolTip('避免覆盖或删除有编号的点')
    h=row(col)
    e.only=check(h,'仅看选区  I',False,lambda on:e.toggle('only',on))
    e.original=check(h,'显示原色',False,lambda on:e.toggle('original',on))
    e.original.setChecked(bool(pref.get('original',False)))
    line(col)
    e.status=label(col,'','status')
    h=row(col)
    label(h,'目标编号')
    e.num=Number();e.num.setRange(1,MAX_ID);e.num.setKeyboardTracking(False)
    e.num.setValue(max(1,m.next_id));h.addWidget(e.num,1)
    btn(h,'新编号',lambda:e.num.setValue(m.next_id))
    e.commit=btn(col,'确认标注    Enter',e.assign,'add')
    h=row(col)
    btn(h,'清空  Esc',e.clear);btn(h,'撤销',e.undo,tip='Ctrl + Z');btn(h,'重做',lambda:e.undo(True),tip='Ctrl + Y')
    h=row(col)
    e.cut=btn(h,'删除选点  Del',e.remove_points,'danger','trash','从输出移除，原件不变')
    e.restore=btn(h,'恢复删点',e.restore_points,tip='恢复本株所有删点及其编号')
    line(col)
    h=row(col)
    label(h,'实例列表','head');h.addStretch()
    label(h,'双击定位  ·  橙字待查','muted')
    e.lst=W.QListWidget();e.lst.setMinimumHeight(56)
    e.lst.setIconSize(Q.QSize(12,12))
    col.addWidget(e.lst,1)
    e.lst.itemDoubleClicked.connect(e.locate)
    h=row(col)
    btn(h,'退回未标',e.release,tip='清除编号，保留点')
    btn(h,'连续重编号',e.compact)
    line(col)
    e.note=label(col,'尚未编辑','foot')
    e.note.setWordWrap(True);e.note.setFixedHeight(44)
    e.appearance(e.dark.isChecked())
