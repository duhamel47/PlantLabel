"""Geometry and optional teacher proposals. No dependency on annotations to make proposals."""
from pathlib import Path
import re
import numpy as np

def scale_mm(xyz):
    # Input lengths are normally centimetres. Only auto-detect for whole plants.
    extent=float(np.ptp(xyz,axis=0).max())
    return 1000. if extent<2 else 1. if extent>160 else 10.

def source_points(path):
    with open(path,'rb') as f:
        head=f.read(2048).split(b'end_header',1)[0]
        props=[s.strip() for s in head.splitlines() if s.startswith(b'property')]
        if not (b'binary_little_endian' in head and b'element vertex 200000' in head and
                props==[b'property '+s for s in [b'float x',b'float y',b'float z',b'uchar red',b'uchar green',b'uchar blue',b'int instance_V68_PWC',b'int instance_Poisson_PWC']]):
            raise ValueError('候选 PLY 格式不符')
        f.seek(len(head)+len(b'end_header'))
        f.readline()
        x=np.fromfile(f,dtype='3f4,3u1,i4,i4',count=200000)
        if len(x)!=200000:raise ValueError('候选点云不完整')
        return x['f0'].copy()

class Bank:
    """Index retained PWC masks. Reject even a single unmatched or duplicated row."""
    def __init__(self,xyz,name,root=None):
        self.items=[]
        self.source=''
        self.cursor=-1
        self.active=None
        self.message='未找到候选缓存，可直接点击豆荚'
        match=re.search(r'D\d{3}[A-Z]\d+P\d+',name.upper())
        from .workspace import HOME
        default=root is None
        root=HOME/'legacy' if default else Path(root)
        if match and default:
            import hashlib
            cache=HOME/'AL1_PWC'/(match.group()+'.npz')
            if cache.is_file():
                with np.load(cache,allow_pickle=False) as a:
                    if a['plant'].item()!=match.group() or a['xyz'].item()!=hashlib.sha256(xyz.astype('<f4',copy=False).tobytes()).hexdigest():
                        self.message='AL1 点序不匹配，使用几何点选'
                        return
                    bits,scores=a['bits'],a['scores']
                    if bits.dtype!=np.uint8 or bits.shape!=(len(scores),25000) or len(xyz)!=200000:raise ValueError('AL1 掩膜格式错误')
                    for i in np.argsort(-scores):
                        ix=np.flatnonzero(np.unpackbits(bits[i]))
                        if len(ix)>=20:self.items.append((float(scores[i]),'AL1 PWC',ix))
                    self.source=match.group()
                    self.message=f'AL1 PWC · {len(self.items)} 个候选'
                return
        if not root.is_dir():return
        paths=[root/'clouds'/(match.group()+'.ply')] if match else sorted((root/'clouds').glob('*.ply'))
        from scipy.spatial import cKDTree
        for p in paths:
            masks=root/'masks'/(p.stem+'.npz')
            if not p.is_file() or not masks.is_file():continue
            ref=source_points(p)
            if np.array_equal(xyz,ref):
                ix=np.arange(len(ref))
            else:
                if len(xyz)>len(ref):continue
                tree=cKDTree(ref)
                if tree.query(xyz[::max(1,len(xyz)//30)])[0].max()>1.e-5:continue
                ds,ix=tree.query(xyz,k=2,distance_upper_bound=1.e-5)
                if not np.all(np.isfinite(ds[:,0])) or np.isfinite(ds[:,1]).any():continue
                ix=ix[:,0]
                if len(np.unique(ix))!=len(ix):continue
            with np.load(masks,allow_pickle=False) as a:
                for method in ('Poisson','V68'):
                    pack=a[method+'_mask_bits']
                    scores=a[method+'_conf']
                    if pack.shape!=(len(scores),25000) or pack.dtype!=np.uint8:raise ValueError('候选掩膜格式错误')
                    for bit,sc in zip(pack,scores):
                        idx=np.flatnonzero(np.unpackbits(bit)[ix])
                        if len(idx)>=20:self.items.append((float(sc),method,idx))
            self.items.sort(key=lambda r:-r[0])
            self.source=p.stem
            self.message=f'{p.stem} · {len(self.items)} 个模型候选' if self.items else '本株没有可用候选'
            return

    def next(self,allowed):
        for j in range(1,len(self.items)+1):
            i=(self.cursor+j)%len(self.items)
            score,method,ix=self.items[i]
            keep=ix[allowed[ix]]
            if len(keep)>=max(20,.65*len(ix)):
                self.cursor=self.active=i
                return keep

    def pick(self,k,allowed):
        options=[i for i,(_,_,ix) in enumerate(self.items) if k in ix and allowed[ix].sum()>=.50*len(ix)]
        self.active=options[0] if options else None
        if self.active is not None:
            ids=self.items[self.active][2]
            return ids[allowed[ids]]

    def describe(self):
        s,name,ix=self.items[self.active]
        return f'{name}  ·  置信度 {s:.2f}'

class Surface:
    """Local anisotropic graph distances with surface-bending penalties, in mm."""
    def __init__(self,xyz,unit=None):
        from scipy.spatial import cKDTree
        self.unit=unit or scale_mm(xyz)
        self.x=np.asarray(xyz,dtype=np.float64)*self.unit
        self.tree=cKDTree(self.x)
        self.cache={}

    def distances(self,k,allowed):
        from scipy.sparse import csr_matrix
        from scipy.sparse.csgraph import dijkstra
        if k in self.cache:return self.cache[k]
        ids=np.array(self.tree.query_ball_point(self.x[k],r=40),dtype=int)
        ids=ids[allowed[ids]]
        if not allowed[k] or len(ids)<15:raise ValueError('此处可用点不足，请改用多边形')
        if len(ids)>45000:raise ValueError('局部点过密，请核对单位或使用圈选')
        X=self.x[ids]
        dst,near=self.tree.query(X,k=17)
        # PCA over nearest points estimates local normals and surface variation.
        hood=self.x[near]
        hood-=hood.mean(1,keepdims=True)
        eig,basis=np.linalg.eigh(hood.transpose(0,2,1)@hood)
        var=np.maximum(0,eig[:,0])/np.maximum(1.e-9,eig.sum(1))
        N=basis[:,:,0]
        rev=np.full(len(self.x),-1,'i')
        rev[ids]=np.arange(len(ids))
        i=np.repeat(np.arange(len(ids)),9)
        j=rev[near[:,1:10].ravel()]
        d=dst[:,1:10].ravel()
        mask=(j>=0)&(d>.00001)&(d<np.minimum(2.1,2.25*np.median(dst[:,1:4])))
        i,j,d=i[mask],j[mask],d[mask]
        direction=(X[i]-X[j])/d[:,None]
        bend=1-np.abs(np.einsum('ij,ij->i',N[i],N[j]))
        jump=np.maximum(abs((direction*N[i]).sum(1)),abs((direction*N[j]).sum(1)))
        w=d*(1+9*bend+10*jump**2+9*np.maximum(var[i],var[j]))
        graph=csr_matrix((w,(i,j)),shape=(len(ids),len(ids)))
        graph=graph.maximum(graph.T)
        cost=dijkstra(graph,directed=True,indices=int(rev[k]),limit=50)
        self.cache[k]=(ids,cost)
        return ids,cost

    def suggest(self,positive,negative,allowed,radius=24,base=None):
        allowed=np.asarray(allowed,dtype=bool)
        def distance(keys):
            result=np.full(len(self.x),np.inf,'f')
            for k in keys:
                ids,cost=self.distances(k,allowed)
                result[ids]=np.minimum(result[ids],cost)
            return result
        a=distance(positive)
        if base is not None:
            # Keep the network mask unless a user explicitly adds a positive seed.
            out=base.copy()
            if len(positive)>1:out |= distance(positive[1:])<=radius
        else:
            out=a<=radius
        if negative:
            b=distance(negative)
            out &= ~((b<a)&(b<=radius*1.25))
        return out & allowed
