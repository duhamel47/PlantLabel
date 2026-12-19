"""Stage the CloudCompare plugin using pinned wheels, without changing global Qt."""
import argparse, os, sys, tempfile, subprocess, shutil, zipfile, re
from pathlib import Path

ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--cc',required=True,type=Path,help='CloudCompare 2.14 installation directory')
parser.add_argument('--wheels',type=Path,help='Local directory of the three Windows wheels')
parser.add_argument('--check',action='store_true',help='Stage and test only')
args=parser.parse_args()
cc=args.cc.resolve()
py=cc/'plugins/Python/python.exe'
site=py.parent/'Lib/site-packages'
if not all(p.exists() for p in [cc/'CloudCompare.exe',cc/'plugins/PythonRuntime.dll',cc/'Qt6Core.dll',site,py]):
    parser.error('CloudCompare with PythonRuntime is required')
env=os.environ.copy()
env.update(PATH=str(cc)+os.pathsep+env['PATH'],PYTHONNOUSERSITE='1')
subprocess.run([py,'-I','-B','-c','import sys,numpy,struct;assert sys.version_info[:2]==(3,13) and struct.calcsize("P")==8;print("NumPy",numpy.__version__)'],env=env,check=True)
package=site/'podlabel_cc'
info=site/'podlabel_cc-1.6.0.dist-info'
if not args.check and (package.exists() or list(site.glob('podlabel_cc*.dist-info'))):
    parser.error('Existing PodLabel detected. Move its package and dist-info outside site-packages first.')
with tempfile.TemporaryDirectory(dir=None if args.check else site) as td:
    stage=Path(td)
    wheels=args.wheels or stage/'wheels'
    if not args.wheels:
        subprocess.run([sys.executable,'-m','pip','download','--no-deps','--only-binary=:all:',
            '--platform','win_amd64','--python-version','313','--implementation','cp','--abi','cp313',
            '-r',ROOT/'requirements.txt','-d',wheels],check=True)
    pkg=stage/package.name
    pkg.mkdir()
    for p in (ROOT/package.name).glob('*.py'):shutil.copyfile(p,pkg/p.name)
    runtime=pkg/'runtime'
    for stem in ['scipy-1.17.1-cp313-cp313','PySide6_Essentials-6.8.3-cp39-abi3','shiboken6-6.8.3-cp39-abi3']:
        whl=wheels/(stem+'-win_amd64.whl')
        with zipfile.ZipFile(whl) as z:
            for n in z.namelist():
                if not n.startswith(('scipy/','scipy.libs/','shiboken6/','PySide6/')):continue
                if n.startswith('PySide6/') and not re.fullmatch(r'PySide6/([^/]+\.py|pyside6\.abi3\.dll|Qt(Core|Gui|Widgets|OpenGL|OpenGLWidgets)\.pyd)',n):continue
                z.extract(n,runtime)
    meta=stage/info.name
    meta.mkdir()
    (meta/'entry_points.txt').write_text('[cloudcompare.plugins]\nPodLabel = podlabel_cc:PodLabel\n',encoding='utf8')
    (meta/'METADATA').write_text('Metadata-Version: 2.1\nName: podlabel-cc\nVersion: 1.6.0\n',encoding='utf8')
    subprocess.run([py,'-I','-B',ROOT/'tests/check.py',stage,cc],check=True,env=env)
    if not args.check:
        pkg.rename(package)
        try:meta.rename(info)
        except Exception:
            package.rename(pkg)
            raise
        print('Installed',package)
