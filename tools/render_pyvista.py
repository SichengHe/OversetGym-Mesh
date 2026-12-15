"""Render pyHyp CGNS grids directly in PyVista."""
import argparse
import gc
from pathlib import Path
import hashlib
import json
import os
import numpy as np
import h5py
import pyvista as pv

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'pyvista_views'
INK = '#233e58'
BLUE = '#4ba6f2'
ORANGE = '#ff9b4a'
TEAL = '#25b6a8'
CASES = ('gust','jetfoil','cylinder','overlap')


def coordinate_arrays(folder, manifest, n):
    info=manifest["snapshots"][n]
    zones={}
    digest=hashlib.sha256()
    with h5py.File(folder/info["cgns"],'r') as f:
        for block in sorted(manifest["blocks"],key=lambda b:b["name"]):
            name=block['name']
            nodes=f['BASE#1'][name]['GridCoordinates']
            x=np.stack([nodes['Coordinate'+k][' data'][()].T for k in 'XYZ'],axis=-1)
            if list(x.shape[:-1]) != block['shape']:
                raise ValueError(f"Wrong dimensions in {name}")
            digest.update((name+str(x.shape)).encode())
            digest.update(np.asarray(x,dtype="<f8").tobytes(order="C"))
            zones[name]=x
    if digest.hexdigest()!=info["cgns_coordinates_sha256"]:
        raise ValueError("Coordinates do not match the recorded CGNS mesh")
    return zones


def panel(x):
    a,b,_=x.shape
    points=x.reshape(-1,3)
    ids=np.arange(a*b).reshape(a,b)
    quads=np.stack((ids[:-1,:-1],ids[1:,:-1],ids[1:,1:],ids[:-1,1:]),axis=-1)
    return pv.PolyData.from_regular_faces(points.copy(),quads.reshape(-1,4))


class View:
    def __init__(self,case,gui=False):
        self.case=case
        self.folder=ROOT/'verified'/case/'run'
        if case=='gust':
            # Prefer a closed reference even when a longer archived movie exists.
            archived=None
            for key in ('mach/flight','flight','mach/gust','gust'):
                candidate=ROOT/'verified'/key/'run'
                if (candidate/'manifest.json').is_file():
                    blocks=json.loads((candidate/'manifest.json').read_text())['blocks']
                    if any(b['name'].endswith('_tip_lo') for b in blocks):
                        self.folder=candidate
                        break
                    archived=archived or candidate
            else:
                self.folder=archived or self.folder
            self.folder=Path(os.environ.get('FLIGHT_RUN',self.folder)).resolve()
        self.meta=json.loads((self.folder/'manifest.json').read_text())
        self.frames=self.meta['snapshots']
        self.cache={}
        self.default=round(.30*(len(self.frames)-1))
        self.plot=pv.Plotter(off_screen=not gui,window_size=(1152,768) if gui else (1440,960),
                            title="OversetGym Mesh  /  PyVista  /  "+case.title())
        self.plot.set_background('#f5f9fe')
        if case=='gust':
            expected={f'wing_{i}_tip_{end}' for i in (1,2) for end in ('lo','hi')}
            self.tips=expected.intersection(b['name'] for b in self.meta['blocks'])
            if self.tips and self.tips!=expected:
                raise ValueError("Incomplete wing tip blocks")
            if not self.tips:
                self.plot.add_text('Archived mesh · Open wing tips',position=(.03,.035),
                                   viewport=True,color=INK,font_size=11,name='tip status')
        self.layers={}
        self.current=-1
        self.goto(self.default)
        self.home()
        self.plot.enable_parallel_projection()
        self.plot.reset_camera_clipping_range()

    def home(self):
        if self.case=='gust':
            self.plot.camera_position=[(2.36,-2.7,2.86),(.56,0.,.04),(0.,0.,1.)]
            scale=.95
        elif self.case=='jetfoil':
            self.plot.camera_position=[(-3.3,-1.7,1.05),(-.05,0.,0.),(0.,0.,1.)]
            scale=1.23
        else:
            self.plot.camera_position=[(0,0,12),(0,0,0),(0,1,0)]
            scale=4.35 if self.case=='cylinder' else 2.65
        self.plot.camera.parallel_scale=scale

    def layer(self,key,x,color,edge=None,alpha=1.,width=1.):
        parts=x if isinstance(x,list) else [x]
        if key in self.layers:
            mesh,_=self.layers[key]
            mesh.points=np.concatenate([p.reshape(-1,3) for p in parts])
            return
        surfaces=[panel(p) for p in parts]
        mesh=surfaces[0] if len(surfaces)==1 else pv.merge(surfaces,merge_points=False)
        if len(surfaces)>1:
            assert np.array_equal(mesh.points,np.concatenate([p.reshape(-1,3) for p in parts]))
        actor=self.plot.add_mesh(mesh,name=key,color=color,style='surface' if edge else 'wireframe',
                                 show_edges=bool(edge),edge_color=edge or color,
                                 line_width=width,opacity=alpha,lighting=bool(edge),
                                 ambient=.48,diffuse=.52,reset_camera=False,render=False)
        self.layers[key]=(mesh,actor)

    def goto(self,i):
        n=int(np.clip(round(i),0,len(self.frames)-1))
        if n==self.current:
            return
        if n not in self.cache:
            self.cache[n]=coordinate_arrays(self.folder,self.meta,n)
        x=self.cache[n]
        if self.case=='gust':
            for name,color,line in [('wing_1',BLUE,'#144c81'),('wing_2',ORANGE,'#903b0f')]:
                w=x[name]
                # End patches have ordinary rectangular i,j connectivity.
                wall=[w[:,:,0]]+[x[k][:,:,0] for k in sorted(self.tips) if k.startswith(name+'_')]
                self.layer(name+' wall',wall,color,line,width=1.2)
                self.layer(name+' collar',w[:,:,-1],line,alpha=.16)
                self.layer(name+' tip sections',[w[:,0],w[:,-1]],line,alpha=.72)
            if self.current<0:
                self.layer('background',x['background'][:,:,4],'#80a6c4',alpha=.35)
        elif self.case=='jetfoil':
            for group,color,line in [('rotor',ORANGE,'#7f330c'),('stator',BLUE,'#184066')]:
                self.layer(group,[v[:,:,0] for k,v in x.items() if k.startswith(group+'_') and k[-1].isdigit()],color,line)
            self.layer('hub',[x[k][:,:,0] for k in ('hub','rotor_drum','stator_drum')],TEAL,'#0c6661')
            self.layer('duct',[x['duct'][:29,:,k] for k in (0,-1)],'#5a819c',alpha=.44)
        else:
            self.layer('collar',x['cylinder'][:,2],'#dbedff','#194982',width=1.3)
            if self.case=='overlap':
                self.layer('background',x['background'][:,:,1],'#7094b1',alpha=.7)
        self.current=n

    def export(self):
        OUT.mkdir(exist_ok=True)
        self.plot.show(auto_close=False,interactive=False)
        self.plot.screenshot(OUT/(self.case+'.png'))
        self.plot.export_html(OUT/(self.case+'.html'))
        print(self.case,'PyVista HTML and PNG saved',flush=True)

    def animate(self):
        if self.case!='gust': return
        self.plot.open_movie(str(OUT/'gust.mp4'),framerate=8,quality=8)
        for n in range(len(self.frames)):
            self.goto(n)
            self.plot.add_text('O V E R S E T G Y M    /    P Y V I S T A',position=(.034,.925),
                               viewport=True,color=INK,font_size=11,name='brand')
            self.plot.add_text('Prescribed wing motion',position=(.032,.865),viewport=True,
                               color=INK,font_size=18,name='title')
            self.plot.add_text(f"{self.frames[n]['time_seconds']*1000:05.1f} ms",position=(.83,.065),
                               viewport=True,color=INK,font_size=16,name='time')
            self.plot.write_frame()

    def interactive(self):
        p=self.plot
        state={'play':True}
        p.add_text("OversetGym Mesh   /   PyVista",position=(.03,.925),viewport=True,
                   color=INK,font_size=13,name='heading')
        def reset():
            self.home()
            p.reset_camera_clipping_range()
            p.render()
        p.add_key_event('r',reset)
        if len(self.frames)>1:
            def hud():
                f=self.frames[self.current]
                stamp=(f"{f['time_seconds']*1000:.1f} ms" if 'time_seconds' in f else f"{f['phase']*360:.0f} deg")
                p.add_text(stamp,position=(.84,.925),viewport=True,font_size=13,color=INK,name='stamp',render=False)
            def toggle():
                state['play']=not state['play']
            def scrub(i):
                self.goto(i)
                hud()
            slider=p.add_slider_widget(scrub,[0,len(self.frames)-1],value=self.current,pointa=(.12,.085),pointb=(.88,.085),
                                       color='#456788',fmt='%.0f',interaction_event='always',tube_width=.004,
                                       slider_width=.014)
            slider.AddObserver("StartInteractionEvent",lambda *_:state.update(play=False))
            p.add_key_event('space',toggle)
            p.add_text("Space  play / pause     Drag  orbit     R  reset",position=(.03,.875),
                       viewport=True,font_size=10,color=INK)
            def tick(*_):
                if state['play']:
                    self.goto((self.current+1)%len(self.frames))
                    slider.GetRepresentation().SetValue(self.current)
                    hud()
                    p.render()
            p.iren.add_observer('TimerEvent',tick)
            p.iren.create_timer(130 if self.case=='gust' else 420)
        p.show()


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('case',nargs='?',choices=CASES+('all',),default='gust')
    ap.add_argument('--export',action='store_true')
    ap.add_argument('--movie',action='store_true')
    a=ap.parse_args()
    for case in CASES if a.case=='all' else [a.case]:
        view=View(case,gui=not a.export)
        if a.export:
            view.export()
            if a.movie: view.animate()
            view.plot.close()
        else:
            view.interactive()
        del view
        gc.collect()
