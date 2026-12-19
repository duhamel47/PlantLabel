"""CloudCompare-hosted OpenGL point pass. No native GL handles shared with CC."""
from PySide6 import QtGui as G, QtOpenGL as L
import numpy as np

VERT="""#version 150
in vec3 position;
in vec4 rgba;
uniform vec3 rowX, rowY, rowZ, pivot;
uniform vec2 zoom, offset;
uniform vec3 settings;
flat out vec3 color;
void main(){
    vec3 p=position-pivot;
    vec2 pos=vec2(dot(rowX,p),dot(rowY,p))*zoom+offset;
    gl_Position=rgba.a>0.0 ? vec4(pos,-dot(rowZ,p)*settings.x,1.) : vec4(2.,2.,2.,1.);
    gl_PointSize=settings.y;
    int i=gl_VertexID+1;
    color=settings.z>0.5 ? vec3(i&255,(i>>8)&255,(i>>16)&255)/255.0 : rgba.rgb;
}"""
FRAG="""#version 150
flat in vec3 color;
out vec4 pixel;
void main(){pixel=vec4(color,1.0);}
"""

class PointsGL:
    def __init__(self,v):
        ctx=v.context()
        self.device=ctx.functions().glGetString(0x1F01)
        self.prog=p=L.QOpenGLShaderProgram()
        for kind,code in [(L.QOpenGLShader.Vertex,VERT),(L.QOpenGLShader.Fragment,FRAG)]:
            if not p.addShaderFromSourceCode(kind,code):raise RuntimeError(p.log())
        p.bindAttributeLocation('position',0)
        p.bindAttributeLocation('rgba',1)
        if not p.link():raise RuntimeError(p.log())
        self.loc={n:p.uniformLocation(n) for n in ('rowX','rowY','rowZ','pivot','zoom','offset','settings')}
        self.vao=L.QOpenGLVertexArrayObject()
        if not self.vao.create():raise RuntimeError('VAO')
        self.vao.bind()
        self.xyz,self.color=L.QOpenGLBuffer(),L.QOpenGLBuffer()
        if not self.xyz.create() or not self.color.create():raise RuntimeError('VBO')
        self.xyz.bind()
        self.xyz.allocate(v.points.tobytes(),v.points.nbytes)
        self.xyz.release()
        self.color.setUsagePattern(L.QOpenGLBuffer.DynamicDraw)
        self.vao.release()
        self.dirty=True
        self.frames=0

    def draw(self,v,size,ids=False):
        f=v.context().functions()
        w,h=size.width(),size.height()
        f.glViewport(0,0,w,h)
        for cap in (0x0BE2,0x0C11,0x0BD0,0x809D,0x8DB9): # blend, scissor, dither, MSAA, sRGB
            f.glDisable(cap)
        f.glEnable(0x0B71) # depth
        f.glEnable(0x8642) # program point size
        f.glDepthFunc(0x0203)
        f.glDepthMask(True)
        bg=(0,0,0) if ids else v.bg
        f.glClearColor(*(float(t)/255 for t in bg),1.)
        f.glClear(0x4100)
        p=self.prog
        self.vao.bind()
        if not p.bind():raise RuntimeError(p.log())
        mat=v.basis()
        for name,row in zip(('rowX','rowY','rowZ','pivot'),(*mat,v.pivot)):
            p.setUniformValue(self.loc[name],G.QVector3D(*map(float,row)))
        scale=.91*min(v.width(),v.height())*v.zoom/v.span
        p.setUniformValue(self.loc['zoom'],G.QVector2D(2*scale/v.width(),-2*scale/v.height()))
        p.setUniformValue(self.loc['offset'],G.QVector2D(2*v.offset[0]/v.width(),-2*v.offset[1]/v.height()))
        p.setUniformValue(self.loc['settings'],G.QVector3D(.45/v.span,float(v.brush+1),float(ids)))
        self.xyz.bind()
        p.setAttributeBuffer(0,0x1406,0,3,12)
        p.enableAttributeArray(0)
        self.color.bind()
        if self.dirty:
            m=v.m
            data=np.empty((len(m.ids),4),'u1')
            data[:,:3]=v.point_colors(slice(None))
            data[:,3]=255
            data[m.deleted,3]=0
            if v.hide:data[m.ids>0,3]=0
            if v.only and m.sel.any():data[~m.sel,3]=0
            self.color.allocate(data.tobytes(),data.nbytes)
            self.dirty=False
        p.setAttributeBuffer(1,0x1401,0,4,4)
        p.enableAttributeArray(1)
        f.glDrawArrays(0,0,len(v.points))
        self.color.release()
        self.vao.release()
        p.release()
        f.glDisable(0x8642)
        f.glDisable(0x0B71)
        if not ids:self.frames+=1

    def owners(self,v,size):
        # Use an independent RGB ID pass at native framebuffer resolution. Only
        # required when picking or painting, never on regular orbit/pan frames.
        if len(v.points)>=2**24:raise ValueError('24-bit ID overflow')
        fbo=L.QOpenGLFramebufferObject(size,L.QOpenGLFramebufferObject.Depth)
        if not fbo.isValid() or not fbo.bind():raise RuntimeError('ID framebuffer')
        try:
            self.draw(v,size,True)
            img=fbo.toImage().convertToFormat(G.QImage.Format_RGBA8888)
            if img.isNull():raise RuntimeError('ID readback')
            a=np.frombuffer(img.constBits(),dtype='<u4').reshape(size.height(),size.width())
            ix=(a&0xffffff).astype('i')-1
            if ix.max()>=len(v.points):raise RuntimeError('ID encoding')
            return ix
        finally:
            fbo.release()
            v.context().functions().glBindFramebuffer(0x8D40,v.defaultFramebufferObject())

    def close(self):
        self.vao.destroy()
        self.xyz.destroy()
        self.color.destroy()
        self.prog.removeAllShaders()
