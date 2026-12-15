"""Draw the vector figures directly from the numerical inputs and results."""
from pathlib import Path
import numpy as np
import reportlab
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics as pm
from reportlab.pdfbase.ttfonts import TTFont

here = Path(__file__).resolve().parent
dest = here.parent/'figures'
dest.mkdir(exist_ok=True)
fonts = Path(reportlab.__file__).parent / 'fonts'
for key,name in [('Book','Vera.ttf'),('Bold','VeraBd.ttf')]:
    pm.registerFont(TTFont(key,str(fonts/name)))
ink,teal,light,red,blue,slate = '#142f47','#006f6d','#b5d6d7','#bd441d','#376e9f','#4e6474'
pale,grey = '#dbe7ed','#8c9eab'
W=464
data=np.load(here/'wings.npz')
first=data['first']
h,edge=data['h'],data['edge']
rows=np.loadtxt(here/'screen.csv',delimiter=',',skiprows=1)
panels=np.load(here/'panels.npz')

def start(name,height):
    global c
    c=Canvas(str(dest/(name+'.pdf')),pagesize=(W,height),invariant=1,initialFontName='Book')
    c.setTitle(name)
    c.setLineJoin(1)
    c.setLineCap(1)
def txt(x,y,s,sz=8,col=ink,bold=False,align='left'):
    c.setFillColor(HexColor(col))
    c.setFont('Bold' if bold else 'Book',sz)
    {'left':c.drawString,'middle':c.drawCentredString,'right':c.drawRightString}[align](x,y,s)
def path(points,col=ink,width=.55,fill=None,closed=False):
    p=c.beginPath()
    p.moveTo(*points[0])
    for xy in points[1:]: p.lineTo(*xy)
    if closed:p.close()
    if fill:c.setFillColor(HexColor(fill))
    c.setLineWidth(width)
    c.setStrokeColor(HexColor(col))
    c.drawPath(p,stroke=1,fill=int(bool(fill)))
def line(x,y,a,b,col=ink,width=.55):path([(x,y),(a,b)],col,width)
def dot(x,y,r,col,stroke='#ffffff',lw=.5):
    c.setLineWidth(lw);c.setFillColor(HexColor(col));c.setStrokeColor(HexColor(stroke))
    c.circle(x,y,r,fill=1,stroke=1)
def mesh(g,col,w,step=1):
    for v in g[::step]:path(v,col,w)
    for v in g.transpose(1,0,2)[::step]:path(v,col,w)
def cross(x,y,size=1.65):
    dot(x,y,size*1.65,red,'#ffffff',.35)
    for sign in [-1,1]:
        line(x-size,y-size*sign,x+size,y+size*sign,'#ffffff',.75)

def aligned():
    start('translation',181)
    q=data['probes'][0,672,[0,2]]
    for i,xc in enumerate([111,353]):
        project=lambda v:np.array([xc,86])+np.array(v)*432.
        txt(xc-108,169,'(a)   Between centre planes' if not i else '(b)   Through a centre plane',9.3,ink,True)
        txt(xc-108,156,'0 flagged probes' if not i else '6,436 flagged probes',8.7,red if i else teal,True)
        g=first[:,16][:,:,[0,2]]
        g=project(g)
        mesh(g,'#a9c5ca',.3)
        path(g[:,0],ink,.9,'#e3eef0',True)
        path(g[:,-1],teal,.72)
        origin=(edge+h*np.array([.5,1.,.5+.5*i]))[[0,2]]
        d=h[[0,2]]
        a=origin+d*np.floor((q-origin)/d)
        x,z=project(a)
        w,l=d*432
        for k in range(-4,6):
            u=x+k*w
            if abs(u-xc)<109:line(u,30,u,149,grey,.42)
        for j in range(-4,4):
            v=z+j*l
            if 30<=v<150:
                line(xc-109,v,xc+109,v,grey,.42)
                for k in range(-4,6):
                    u=x+k*w
                    if abs(u-xc)<109: dot(u,v,1.48,slate,lw=.22)
        path([(x,z),(x+w,z),(x+w,z+l),(x,z+l)],red if i else teal,1.45,closed=True)
        for j in (0,1):
            for k in (0,1):
                if not j and i:cross(x+k*w,z)
                else:dot(x+k*w,z+j*l,2.45,ink)
        dot(*project(q),2.95,'#f8b52e',ink,.9)
        if i:
            for k in (-1,2):
                if abs(x+k*w-xc)<.14*432: cross(x+k*w,z,1.25)
    line(232,28,232,176,pale,.65)
    dot(11,10,2.8,'#f8b52e',ink,.85);txt(18,7.4,'Probe',8)
    dot(81,10,2.2,ink);txt(88,7.4,'Fluid centre',8)
    cross(177,10);txt(185,7.4,'Solid centre',8)
    line(269,10,283,10,teal,1);txt(289,7.4,'Collar edge',8)
    line(366,10,380,10,grey,.65);txt(386,7.4,'Centre lattice',8)
    c.save()

def cases():
    start('cases',130)
    c.setLineWidth(.3)
    for x in [137,321]:line(x,10,x,126,pale,.75)
    txt(66,118,'(a)   Cylinder',9.3,ink,True,'middle')
    txt(229,118,'(b)   Tandem wings',9.3,ink,True,'middle')
    txt(395,118,'(c)   Fan rotor',9.3,ink,True,'middle')
    cc=panels['cylinder']*12.7+[66,65]
    mesh(cc,blue,.26,2)
    path(cc[:,0],ink,1,'#d7e9ee',True)
    path(cc[:,-1],ink,.6)
    for j,col in [(1,blue),(0,teal)]:
        xyz=first[:25,:,0,:].copy()
        xyz[:,:,0]+=.9*j
        xy=np.column_stack((xyz.reshape(-1,3)[:,1],xyz.reshape(-1,3)[:,0]))
        proj=xy @ np.array([[77,17],[39,-53]]) + np.array([205,94])
        g=proj.reshape(25,33,2)
        path(np.vstack((g[0],g[1:,-1],g[-1,-2::-1],g[-2::-1,0])),col,.8,'#e7f3f4',True)
        mesh(g,col,.34,2)
    mid=np.array([395,65])
    ring=panels['ring']*354+mid
    path(ring,ink,2.0,'#f6fafb',True)
    for k in sorted(name for name in panels if name.startswith('rotor_')):
        xy=panels[k][:,:,1:]*354+mid
        path(np.vstack((xy[0],xy[1:,-1],xy[-1,-2::-1],xy[-2::-1,0])),ink,.25)
        for curve in xy[::6]:path(curve,teal,.39)
        for curve in xy[:,::2].transpose(1,0,2):path(curve,blue,.33)
    dot(*mid,20.8,'#d7e9ee',ink,.9)
    for x,label in [(66,'1 block  /  7,680 cells'),(229,'7 blocks  /  39,232 cells'),(395,'270 blocks  /  535,920 cells')]:
        txt(x,4,label,8.15,slate,False,'middle')
    c.save()

def clearance():
    start('clearance',119)
    for i,xc in enumerate([110,354]):
        txt(xc,106,'(a)   All translations clear' if not i else '(b)   A failing translation',9.3,ink,True,'middle')
        x,y=xc-30,54
        b=68 if not i else 24
        path([(x+b-13,5),(x+118,5),(x+118,98),(x+b+12,98)],'#e0e9ed',.3,'#e0e9ed',True)
        line(x+b-13,5,x+b+12,98,ink,1.1)
        c.setDash([3,2])
        path([(x-40,y-40),(x+40,y-40),(x+40,y+40),(x-40,y+40)],teal,.9,closed=True)
        c.setDash([])
        l,r,t,bt=x-9,x+31,y+11,y-29
        path([(l,bt),(r,bt),(r,t),(l,t)],red if i else teal,1.25,closed=True)
        for a in [l,r]:
            for v in [bt,t]:
                if i and a==r: cross(a,v)
                else: dot(a,v,2.55,ink)
        dot(x,y,3,'#f8b52e',ink,.85)
        txt(x+6,y-10,'q',9,ink,True)
        txt(x+91,50,'Solid',8.2,slate,True,'middle')
        txt(x-46,y+15,'1 / r',8,teal,False,'right')
        line(x-40,y+4,x-40,y+11,teal,.65)
        line(x-40,y+7.5,x-2,y+7.5,teal,.65)
        line(x,y+4,x,y+11,teal,.65)
    line(232,4,232,114,pale,.7)
    c.save()

def results():
    start('sampling',166)
    x0,x1=34,454
    a=rows[::8]
    t=x0+a[:,1]*(x1-x0)/150
    panels=[(99,147,0,7000,[0,3000,6000]),(24,73,6.6,7.4,[6.6,7,7.4])]
    for j,(lo,hi,v0,v1,marks) in enumerate(panels):
        scale=lambda v:lo+(v-v0)*(hi-lo)/(v1-v0)
        for tick in marks:
            z=scale(tick)
            line(x0,z,x1,z,pale,.6)
            txt(x0-6,z-2.5,format(tick,',g'),7.4,slate,False,'right')
        for n in [0,30,60,90,120,150]:
            u=x0+n*(x1-x0)/150
            line(u,lo,u,hi,pale,.42)
            if j:txt(u,13,str(n),7.5,slate,False,'middle')
        if not j:
            txt(x0,156,'(a)   Flagged probes at base spacing',8.8,ink,True)
            line(284,159,296,159,teal,1.7);txt(300,156,'Original',7.8,teal)
            line(355,159,367,159,red,1.6);txt(372,156,'Half step in y, z',7.8,red)
            for k,col in [(7,red),(4,teal)]:
                q=scale(a[:,k])
                path(list(zip(t,q)),col,1.22)
                for xx,yy in zip(t,q):dot(xx,yy,1.52,col,lw=.2)
        else:
            txt(x0,82,'(b)   Reciprocal clearance by pose',8.8,ink,True)
            line(285,85,297,85,blue,1.6);txt(302,82,'1 / clearance',7.8,blue)
            c.setDash([3,2]); line(385,85,397,85,red,1.1)
            line(x0,scale(7),x1,scale(7),red,.85); c.setDash([])
            txt(401,82,'r = 7',7.8,red)
            q=scale(1/a[:,2])
            path(list(zip(t,q)),blue,1.28)
            for xx,yy in zip(t,q):dot(xx,yy,1.55,blue,lw=.25)
            for k in [12,28]:dot(t[k],q[k],2.55,red,lw=.3)
    txt((x0+x1)/2,1.6,'Time (ms)',8,ink,False,'middle')
    c.save()
if __name__=='__main__':
    aligned(); cases(); clearance(); results()
