"""Local palette and scalable line art for the annotation workspace."""
import os
from pathlib import Path
from PySide6 import QtCore as Q, QtGui as G, QtWidgets as W
from .workspace import HOME,put_json,read_json

def prefs_file():
    return Path(os.environ.get('PODLABEL_UI_HOME',str(HOME)))/'appearance.json'

def settings():
    try:
        s=read_json(prefs_file())
        return s if isinstance(s,dict) else {}
    except (ValueError,OSError):return {}

def store(s):
    try:put_json(prefs_file(),s)
    except OSError:return False
    return True

def icon(name,color):
    pic=G.QPixmap(64,64)
    pic.fill(Q.Qt.transparent)
    p=G.QPainter(pic)
    p.setRenderHint(G.QPainter.Antialiasing)
    p.scale(4,4)
    def ink(c,w=1.4):
        p.setPen(G.QPen(G.QColor(c),w,Q.Qt.SolidLine,Q.Qt.RoundCap,Q.Qt.RoundJoin))
    ink(color)
    def line(x,y,u,v):p.drawLine(Q.QPointF(x,y),Q.QPointF(u,v))
    def circle(x,y,r):p.drawEllipse(Q.QPointF(x,y),r,r)
    if name=='logo':
        p.setPen(Q.Qt.NoPen)
        grad=G.QLinearGradient(1,0,14,16)
        grad.setColorAt(0,G.QColor('#43B0FF'));grad.setColorAt(1,G.QColor('#1056EC'))
        p.setBrush(grad)
        p.drawRoundedRect(Q.QRectF(0,0,16,16),4,4)
        p.setBrush(Q.Qt.NoBrush);ink('#ffffff',.85)
        path=G.QPainterPath(Q.QPointF(3.1,12.8))
        path.cubicTo(3,6,5,3,13.1,3)
        path.cubicTo(12,10,10,12,3.1,12.8)
        p.drawPath(path)
        p.setBrush(G.QColor('white'));p.setPen(Q.Qt.NoPen)
        for i in range(3):circle(5.55+2.32*i,10.05-2.26*i,1.02)
    elif name=='box':
        p.drawRoundedRect(Q.QRectF(1.7,3,12.6,10),1.5,1.5)
    elif name=='poly':
        a=[(2,6),(8,2),(14,6),(11,14),(4,12)]
        p.drawPolygon(G.QPolygonF([Q.QPointF(*xy) for xy in a]))
        p.setBrush(G.QColor(color))
        for x,y in a:circle(x,y,.85)
    elif name=='pick':
        circle(8,8,4.6)
        for x,y,u,v in [(8,1,8,4),(8,12,8,15),(1,8,4,8),(12,8,15,8)]:line(x,y,u,v)
        circle(8,8,.7)
    elif name=='trash':
        line(2,4,14,4);line(6,1.7,10,1.7)
        line(4,4,4.7,14);line(4.7,14,11.3,14);line(11.3,14,12,4)
        line(6.7,7,6.7,11);line(9.3,7,9.3,11)
    elif name in ('prev','next'):
        x=10 if name=='prev' else 6
        line(x,3,16-x,8);line(16-x,8,x,13)
    elif name=='theme':
        circle(8,8,6)
        p.setBrush(G.QColor(color))
        p.drawPie(Q.QRectF(2,2,12,12),90*16,180*16)
    elif name=='check':
        line(2,8,6,12);line(6,12,14,4)
    p.end()
    return G.QIcon(pic)

def dot(color):
    pm=G.QPixmap(32,32)
    pm.fill(Q.Qt.transparent)
    p=G.QPainter(pm)
    p.setRenderHint(G.QPainter.Antialiasing)
    p.setPen(Q.Qt.NoPen)
    p.setBrush(color)
    p.drawEllipse(3,3,26,26)
    p.end()
    return G.QIcon(pm)

def chevron(widget,spin=False):
    p=G.QPainter(widget)
    p.setRenderHint(G.QPainter.Antialiasing)
    p.setPen(G.QPen(G.QColor('#abc1d9' if widget.window().v.dark else '#596775'),1.35))
    x=widget.width()-12
    for side in ((-1,1) if spin else (1,)):
        y=widget.height()*(.5+.22*side if spin else .5)
        for dx in (-4,4):
            p.drawLine(Q.QPointF(x+dx,y-side*1.5),Q.QPointF(x,y+side*1.5))
    p.end()

class Menu(W.QComboBox):
    def paintEvent(self,event):
        super().paintEvent(event)
        chevron(self)

class Number(W.QSpinBox):
    def paintEvent(self,event):
        super().paintEvent(event)
        chevron(self,True)

class PickButton(W.QPushButton):
    def nextCheckState(self):
        if not self.isChecked():super().nextCheckState()

class Switch(W.QCheckBox):
    def hitButton(self,pos):
        return self.rect().contains(pos)

    def paintEvent(self,event):
        p=G.QPainter(self)
        p.setRenderHint(G.QPainter.Antialiasing)
        cy=self.height()/2
        dark=self.window().v.dark
        active=self.isChecked()
        p.setPen(Q.Qt.NoPen)
        p.setBrush(G.QColor(('#0a84ff' if dark else '#0071e3') if active else ('#575961' if dark else '#c9cdd5')))
        p.drawRoundedRect(Q.QRectF(1,cy-8,28,16),8,8)
        p.setBrush(G.QColor('white'))
        p.drawEllipse(Q.QPointF(21 if active else 9,cy),6,6)
        p.setPen(G.QColor('#eff1f8' if dark else '#24252a'))
        p.drawText(self.rect().adjusted(35,0,0,0),Q.Qt.AlignLeft|Q.Qt.AlignVCenter,self.text())
        if self.hasFocus() and not self.underMouse():
            p.setBrush(Q.Qt.NoBrush)
            p.setPen(G.QPen(G.QColor('#54a5ff'),1))
            p.drawRoundedRect(self.rect().adjusted(0,0,-1,-1),6,6)
        p.end()

def sheet(dark):
    if dark:
        bg,panel,fg,muted,edge,control,hover,tint,link,warn=('#16171b','#212328','#f4f5f7','#a5acb9','#373a42','#2e3037','#414552','#183b61','#67b4ff','#ff827d')
    else:
        bg,panel,fg,muted,edge,control,hover,tint,link,warn=('#f2f3f6','#ffffff','#1d1d20','#606774','#dfe2e8','#f0f2f6','#e4e8f0','#e5f1ff','#0064cc','#c4312a')
    return f"""
    QDialog#editor, QDialog#picker, QMessageBox, QDialog#confirm {{background:{bg}}}
    QWidget {{font: 13px 'Microsoft YaHei UI';color:{fg}}}
    QFrame#panel,QFrame#bar {{background:{panel};border:1px solid {edge};border-radius:14px}}
    QLabel {{background:transparent}}
    QLabel#brand {{font: bold 19px 'Segoe UI'}}
    QLabel#head {{font-weight:bold;font-size:16px}}
    QLabel#status {{color:{link};font-weight:bold}}
    QLabel#muted,QLabel#guide {{color:{muted};font-size:12px}}
    QLabel#foot {{color:{muted};font-size:12px;padding:2px 0}}
    QFrame#separator {{background:{edge};max-height:1px}}
    QFrame#segment {{background:{control};border-radius:10px}}
    QPushButton,QSpinBox,QComboBox,QLineEdit {{background:{control};border:1px solid transparent;
       padding:5px 9px;border-radius:8px;min-height:18px}}
    QSpinBox,QComboBox {{padding-right:18px}}
    QComboBox::drop-down {{border:0;width:22px}}
    QSpinBox::up-button,QSpinBox::down-button {{border:none;width:20px}}
    QSpinBox:focus,QComboBox:focus,QLineEdit:focus {{border:1px solid {link}}}
    QPushButton#tool {{background:transparent;padding:4px 9px;border-radius:7px}}
    QPushButton:hover,QPushButton#tool:hover,QComboBox:hover {{background:{hover}}}
    QPushButton:pressed {{background:{tint};color:{link}}}
    QPushButton#tool:checked {{background:{panel};color:{link};border:1px solid {edge};font-weight:bold}}
    QPushButton#danger {{color:{warn};background:transparent;border:1px solid {edge}}}
    QPushButton#danger:hover {{background:{tint};color:{warn}}}
    QPushButton#remove {{background:#cf3731;color:white;font-weight:bold;padding:7px 14px}}
    QPushButton#primary,QPushButton#add {{background:#0071e3;color:white;font-weight:bold;padding:7px 14px;border-radius:10px}}
    QPushButton#add {{font-size:15px;min-height:24px}}
    QPushButton#primary:hover,QPushButton#add:hover {{background:#1284ff}}
    QPushButton:disabled,QPushButton#danger:disabled,QPushButton#add:disabled,QComboBox:disabled {{color:{muted};background:{control};border:1px solid transparent}}
    QCheckBox {{spacing:6px;padding:2px 0}}
    QCheckBox::indicator {{width:29px;height:16px}}
    QListWidget,QComboBox QAbstractItemView {{background:{panel};color:{fg};border:none;outline:none;
        selection-background-color:{tint};selection-color:{link}}}
    QListWidget::item {{padding:5px 8px;border-radius:6px}}
    QListWidget::item:hover {{background:{control}}}
    QListWidget::item:selected {{background:{tint};color:{link}}}
    QScrollBar:vertical {{background:transparent;width:8px;margin:0}}
    QScrollBar::handle:vertical {{background:{edge};border-radius:4px;min-height:18px}}
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0}}
    QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {{background:transparent}}
    QToolTip {{background:{panel};color:{fg};border:1px solid {edge};padding:5px}}
    """
