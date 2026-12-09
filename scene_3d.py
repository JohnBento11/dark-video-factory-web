"""DVF / Motion 3D — lightweight CPU rasterizer, articulated original clay figures.

Real perspective-projected 3D meshes rendered every frame. No image/video API.
"""
from __future__ import annotations
import math, random, re, subprocess, wave
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

VERSION = "motion3d-v1"
TAU = math.tau
SKIN=(225,222,209); COAT=(42,128,131); PANTS=(51,67,85); SHOE=(29,42,55); DARK=(27,31,40)
LIGHT=np.array([-0.6,0.9,0.65]); LIGHT/=np.linalg.norm(LIGHT)
def vec(value): return np.asarray(value,dtype=np.float32)
def unit(v):
    v=vec(v); return v/max(1e-7,float(np.linalg.norm(v)))

def mesh_sphere(n=22,m=14):
    vertices=[]
    for j in range(m+1):
        ph=math.pi*j/m
        for i in range(n):
            th=TAU*i/n; vertices.append((math.sin(ph)*math.cos(th),math.cos(ph),math.sin(ph)*math.sin(th)))
    faces=[]
    for j in range(m):
        for i in range(n):
            a=j*n+i;b=j*n+(i+1)%n;c=(j+1)*n+i;d=(j+1)*n+(i+1)%n
            if j:faces.append((a,c,b))
            if j<m-1:faces.append((b,c,d))
    return vec(vertices),np.asarray(faces)
def mesh_cylinder(n=14,top=1.0):
    vertices=[(math.cos(TAU*i/n),-1,math.sin(TAU*i/n)) for i in range(n)]+[(top*math.cos(TAU*i/n),1,top*math.sin(TAU*i/n)) for i in range(n)]+[(0,-1,0),(0,1,0)]
    faces=[]
    for i in range(n):
        j=(i+1)%n
        faces.extend([(i,j,n+i),(j,n+j,n+i),(2*n,j,i),(2*n+1,n+i,n+j)])
    return vec(vertices),np.asarray(faces)
SPHERE=mesh_sphere(); SPHERE_LOW=mesh_sphere(8,5); CYL=mesh_cylinder(); CONE=mesh_cylinder(10,0.02)
BOX_V=vec([(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)])
BOX_F=np.asarray([(0,2,1),(0,3,2),(4,5,6),(4,6,7),(0,4,7),(0,7,3),(1,2,6),(1,6,5),(0,1,5),(0,5,4),(3,7,6),(3,6,2)])
BOX=(BOX_V,BOX_F)

class Geometry:
    def __init__(self):self.tris=[];self.cols=[]
    def add(self,mesh,center,scale,color,rotation=None):
        vertices,faces=mesh
        v=vertices*vec(scale)
        if rotation is not None:v=v@rotation.T
        v+=vec(center)
        tri=v[faces]; normal=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
        length=np.linalg.norm(normal,axis=1)
        keep=length>1e-6; tri=tri[keep]; normal=normal[keep]; length=length[keep]
        normal=normal/length[:,None]
        # Winding-independent outward normals for convex primitives.
        center_dist=tri.mean(axis=1)-vec(center)
        normal*=np.where(np.sum(normal*center_dist,axis=1)>=0,1,-1)[:,None]
        shade=.46+.54*np.maximum(0,normal@LIGHT)
        col=np.clip(vec(color)[None,:]*shade[:,None]+np.array([8,10,13]),0,255).astype(np.uint8)
        self.tris.append(np.concatenate([tri,normal[:,None,:]],axis=1));self.cols.append(col)
    def ell(self,p,s,c,low=False,rotation=None):self.add(SPHERE_LOW if low else SPHERE,p,s,c,rotation)
    def box(self,p,s,c,rotation=None):self.add(BOX,p,s,c,rotation)
    def cyl(self,p,s,c,cone=False):self.add(CONE if cone else CYL,p,s,c)
    def bone(self,a,b,r,c,stretch=1.05):
        a,b=vec(a),vec(b); axis=b-a; length=float(np.linalg.norm(axis)); y=unit(axis)
        if length<1e-6:return
        x=unit(np.cross(y,[0,0,1] if abs(y[2])<.92 else [1,0,0]));z=unit(np.cross(x,y))
        self.ell((a+b)/2,(r,length*.5*stretch+r*.27,r),c,rotation=np.column_stack((x,y,z)))
    def arrays(self):
        return np.concatenate(self.tris,axis=0),np.concatenate(self.cols,axis=0)

def classify(scene):
    text=str(scene.get('setting','')).lower()
    if text in ('lighthouse','forest','city','interior','desert','space','mountain','ocean'):return text
    t=(str(scene.get('visual',''))+' '+str(scene.get('narration',''))).lower()
    for name,words in [('lighthouse',('farol','lighthouse','coast','costa','cliff')),('forest',('floresta','forest','woods','árvore','jungle')),('city',('city','urban','cidade','rua','street','building')),('interior',('room','casa','quarto','interior','laboratório','lab','desk','office','sala')),('desert',('deserto','desert','pyramid','areia','sand')),('space',('space','moon','espaço','lua','planet','planeta','starship')),('ocean',('ocean','mar ','ocean','sea ','navio','ship')),('mountain',('mountain','montanha','cave','caverna'))]:
        if any(x in t for x in words):return name
    return 'mountain'

def action_for(scene,index):
    val=str(scene.get('action','')).lower()
    if val in ('walk','run','point','talk','discover','look','idle'):return val
    t=(str(scene.get('visual',''))+' '+str(scene.get('narration',''))).lower()
    for a,words in [('run',('run','corre','foge','running')),('point',('point','aponta','shows','indica')),('discover',('discover','descobr','encontr','find','reveal')),('walk',('walk','caminh','approach','aproxima')),('look',('look','observ','olha','watch'))]:
        if any(k in t for k in words): return a
    return ('walk','point','discover','talk')[index%4]

def environment(kind,seed):
    rng=random.Random(seed);g=Geometry()
    # Original miniature sets. Props are placed in the rear; characters stay readable.
    if kind=='lighthouse':
        x,z=1.35,-2.6
        g.ell((x,-.19,z),(1.6,.35,1.45),(56,71,84),True)
        for j in range(5):
            r=.49-j*.045
            g.cyl((x,.36+j*.51,z),(r,.26,r), (210,216,208) if j%2==0 else (165,65,56))
        g.cyl((x,2.72,z),(.43,.16,.43),(43,61,70));g.cyl((x,2.99,z),(.32,.18,.32),(234,183,88))
        g.cyl((x,3.25,z),(.49,.17,.49),(35,54,65),True)
        g.box((x,.32,z+.47),(.17,.31,.06),(48,53,63))
        for i in range(13):
            xx=rng.uniform(-3.5,3.5); zz=rng.uniform(-4.6,-1.05)
            g.ell((xx,-.02,zz),(rng.uniform(.15,.52),rng.uniform(.09,.3),rng.uniform(.2,.62)),(53,70,82),True)
        for i in range(8):
            g.box((-1.8+i*.46,-.025,-4.4-i*.10),(.14,.025,.045),(93,151,157))
    elif kind=='forest':
        for i in range(15):
            x=rng.choice([-1,1])*rng.uniform(1.0,4.0);z=rng.uniform(-6,-1.1);h=rng.uniform(1.45,3.3)
            g.cyl((x,h*.23,z),(.13,h*.23,.13),(70,64,57))
            for j in range(3):
                g.cyl((x,h*(.46+j*.19),z),(.58-j*.13,h*.22,.58-j*.13),(30+j*6,82+j*6,75+j*7),True)
        for i in range(6):g.ell((rng.uniform(-3,3),.06,rng.uniform(-5,-1)),(.36,.16,.27),(78,98,95),True)
    elif kind=='city':
        for i in range(11):
            x=-4+i*.8;z=-4.0-rng.random()*1.7;h=rng.uniform(1.5,4.6)
            g.box((x,h*.5,z),(.34,h*.5,.65),(39+rng.randrange(32),57+rng.randrange(28),79+rng.randrange(28)))
            for j in range(1,int(h/.5)):
                for k in (-.13,.13):
                    if rng.random()<.65:g.box((x+k,j*.48,z+.655),(.065,.115,.012),(208,172,98))
        for x in (-1.5,1.6):
            g.cyl((x,.92,-1.8),(.04,.92,.04),(51,61,72));g.ell((x,1.87,-1.8),(.13,.11,.13),(234,189,105),True)
    elif kind=='interior':
        g.box((0,1.3,-3.3),(3.7,1.6,.14),(52,72,87))
        g.box((1.4,1.1,-3.1),(.7,1.07,.09),(22,42,54))
        g.box((1.4,1.1,-3.0),(.57,.94,.03),(92,125,133))
        g.box((-1.6,.83,-1.8),(.8,.09,.53),(157,111,77))
        for x in (-2.23,-.98):
            for z in (-2.15,-1.44):g.box((x,.38,z),(.07,.38,.07),(83,65,55))
        g.box((-1.85,1.04,-1.8),(.16,.15,.12),(170,96,73))
        g.cyl((-1.3,1.07,-1.8),(.08,.2,.08),(194,168,124))
    elif kind=='desert':
        for i in range(5):
            x=-3+i*1.5; z=-3-rng.random()*2;h=rng.uniform(.7,2.4)
            g.cyl((x,h/2,z),(.85,h/2,.85),(163,126,81),True)
        for i in range(8):g.ell((rng.uniform(-3,3),.04,rng.uniform(-5,-1)),(.3,.12,.27),(141,107,78),True)
    elif kind=='space':
        g.ell((1.7,2.5,-5.4),(1.2,1.2,1.2),(159,112,78))
        for i in range(12):g.ell((rng.uniform(-3,3),.04,rng.uniform(-5,-1)),(.36,.14,.36),(78,81,107),True)
    else:
        for i in range(8):
            x=-4+i*1.1;z=-4.4-rng.random()*1.6;h=rng.uniform(1,3.8)
            g.cyl((x,h*.5,z),(.95,h*.5,1.0),(41+rng.randrange(15),65+rng.randrange(14),82+rng.randrange(10)),True)
        for i in range(9):g.ell((rng.uniform(-3,3),.05,rng.uniform(-4,-1.2)),(.32,.18,.34),(73,102,114),True)
    # Floating atmospheric fireflies / dust are handled in the backdrop.
    return g.arrays()

def puppet(t,duration,index,action,amp):
    g=Geometry(); phase=TAU*t*(1.7 if action=='run' else 1.15)
    moving=action in ('walk','run')
    progress=0 if duration<=0 else t/duration
    shift=(-.63+.76*progress) if moving else -.38+(.07*math.sin(t*1.7))
    bob=(.055*abs(math.sin(phase)) if moving else .018*math.sin(t*2.5))
    if action=='discover':bob+=.08*math.sin(min(1,progress)*math.pi)
    base=vec((shift,bob,.51))
    def at(p):return base+vec(p)
    # Ground contact: low dark ellipse, separated from body bounce.
    g.ell((shift,.012,.51),(.50,.025,.26),(19,37,47),True)
    hip=at((0,1.04,0)); torso=at((0,1.47,0)); shoulder_y=1.76
    g.ell(hip,(.32,.27,.22),PANTS)
    g.ell(torso,(.39,.49,.26),COAT)
    g.ell(at((0,1.78,-.04)),(.28,.17,.19),(29,96,104))
    # Tiny collar and belt details.
    g.ell(at((0,1.93,0)),(.15,.16,.14),SKIN)
    g.box(at((0,1.16,.21)),(.20,.035,.022),(31,80,90))
    for side in (-1,1):
        s=phase+(0 if side==1 else math.pi)
        swing=.34*math.sin(s) if moving else .035*math.sin(t*1.4+side)
        lift=max(0,.16*math.cos(s)) if moving else 0
        h=at((side*.17,1.02,0)); k=at((side*.19,.59,.15+swing*.45)); foot=at((side*.22,.19+lift,swing))
        g.bone(h,k,.137,PANTS);g.bone(k,foot,.118,PANTS);g.ell(at((side*.22,.12+lift,.12+swing)),(.16,.11,.25),SHOE)
        shoulder=at((side*.36,shoulder_y,0))
        if moving:
            elbow=at((side*.47,1.34,-swing*.63)); hand=at((side*.45,1.02,-swing))
        elif action=='point' and side==1:
            wave=.08*math.sin(t*3); elbow=at((.63,1.64,.12));hand=at((.93,1.82+wave,.14))
        elif action=='discover':
            elbow=at((side*.47,1.40,.13));hand=at((side*.33,1.66,.40))
        elif action=='talk':
            elbow=at((side*.49,1.34,.12));hand=at((side*.55,1.30+.23*math.sin(t*3+side),.40))
        else:
            elbow=at((side*.45,1.32,.06));hand=at((side*.43,1.00,.12+.05*math.sin(t*2+side)))
        g.bone(shoulder,elbow,.13,COAT);g.bone(elbow,hand,.106,COAT);g.ell(hand,(.12,.126,.11),SKIN)
    # A small, distinctive original clay figure with face features.
    head=at((.028*math.sin(t*1.3),2.23,0.018))
    g.ell(head,(.38,.43,.34),SKIN)
    # Minimal, matte clay face; avoids lifelike or copyrighted characters.
    blink=0.12 if math.sin(t*1.15+index)>.995 else 1
    for s in (-1,1):
        g.ell(head+vec((s*.115,.048,.315)),(.034,.048*blink,.023),DARK)
        g.ell(head+vec((s*.107,.065,.334)),(.009,.011*blink,.008),(250,247,233),True)
    mouth=.010+.038*min(1,max(0,amp))
    g.ell(head+vec((0,-.127,.326)),(.068,mouth,.020),(73,76,75),True)
    return g.arrays()

@dataclass
class Camera:
    position: np.ndarray
    target: np.ndarray
    width: int
    height: int
    def basis(self):
        forward=unit(self.target-self.position);right=unit(np.cross(forward,[0,1,0]));up=unit(np.cross(right,forward))
        return np.column_stack((right,up,forward))
    def raster(self,tri,col,image):
        pos=tri[:,:3,:]; normals=tri[:,3,:]; center=pos.mean(axis=1)
        visible=np.sum(normals*(self.position-center),axis=1)>0
        pos=pos[visible];col=col[visible];cam=(pos-self.position)@self.basis()
        good=np.min(cam[:,:,2],axis=1)>.12
        cam=cam[good];col=col[good]
        if not len(cam):return image
        f=self.height*.89
        px=cam[:,:,0]*f/cam[:,:,2]+self.width*.5
        py=-cam[:,:,1]*f/cam[:,:,2]+self.height*.5
        coords=np.stack([px,py],axis=2).astype(np.int32)
        depth=cam[:,:,2].mean(axis=1)
        on_screen=(coords[:,:,0].max(axis=1)>=0)&(coords[:,:,0].min(axis=1)<self.width)&(coords[:,:,1].max(axis=1)>=0)&(coords[:,:,1].min(axis=1)<self.height)
        coords=coords[on_screen];col=col[on_screen];depth=depth[on_screen]
        fog=np.clip((depth-4)/17,0,.45)[:,None]
        col=(col*(1-fog)+np.array([59,89,104])*fog).astype(np.uint8)
        draw=ImageDraw.Draw(image)
        for k in np.argsort(depth)[::-1]:
            draw.polygon([tuple(p) for p in coords[k]],fill=tuple(col[k]))
        return image

class Scene:
    def __init__(self,scene,index,seed,width,height):
        self.index=index;self.width=width;self.height=height;self.setting=classify(scene);self.action=action_for(scene,index)
        self.static=environment(self.setting,seed);w,h=width,height
        palettes={'desert':((37,50,65),(134,105,85)),'space':((11,18,39),(56,71,95)),'city':((14,31,54),(63,93,109)),'interior':((20,35,48),(81,104,110))}
        top,mid=palettes.get(self.setting,((14,34,52),(66,108,120)))
        y=np.arange(h,dtype=np.float32)/max(1,h-1); weight=np.minimum(1,y*1.8)[:,None]
        colors=np.asarray(top)*(1-weight)+np.asarray(mid)*weight
        ground=y>.59
        colors[ground]=np.asarray((37,59,67))*(1-((y[ground]-.59)*.9))[:,None]+np.array((6,10,14))
        sky=Image.fromarray(np.repeat(colors[:,None,:],w,axis=1).astype(np.uint8),'RGB')
        draw=ImageDraw.Draw(sky)
        if self.setting!='interior':
            # Deliberate soft moon and horizon atmosphere, no external assets.
            x,y0=int(w*.73),int(h*.20);r=max(4,int(min(w,h)*.075))
            haze=Image.new('RGB',(w,h));d=ImageDraw.Draw(haze);d.ellipse((x-r*2,y0-r*2,x+r*2,y0+r*2),fill=(22,32,31))
            from PIL import ImageChops
            sky=ImageChops.add(sky,haze.filter(ImageFilter.GaussianBlur(r)))
            draw=ImageDraw.Draw(sky);draw.ellipse((x-r,y0-r,x+r,y0+r),fill=(177,191,182))
            rng=random.Random(seed+8)
            for _ in range(36):
                xx=rng.randrange(w);yy=rng.randrange(max(1,int(h*.45)));draw.point((xx,yy),fill=(125,157,164))
        # Soft atmospheric ground and film-like vignette; no visible editor grid.
        hy=int(h*.59);draw.line((0,hy,w,hy),fill=(51,78,86),width=1)
        yy,xx=np.ogrid[0:h,0:w]
        vignette=np.clip(1-.29*((xx-w/2)/(w/2))**2-.16*((yy-h/2)/(h/2))**2,.55,1)
        self.background=Image.fromarray((np.asarray(sky)*vignette[:,:,None]).astype(np.uint8),'RGB')
    def frame(self,t,duration,amp=0.0):
        w,h=self.width,self.height
        ratio=w/h
        # Alternate subtle cinematic angles, keep the same visual identity.
        swing=.25*math.sin(t*.45+self.index*.7)
        cam=Camera(vec((.8+swing,2.1,5.9-(.5*min(1,t/max(.01,duration))))),vec((.10,1.45,-.25)),w,h)
        pt,pc=puppet(t,duration,self.index,self.action,amp)
        static_t,static_c=self.static
        out=cam.raster(np.concatenate([static_t,pt]),np.concatenate([static_c,pc]),self.background.copy())
        return out

def audio_amplitude(path,frames,fps):
    if not path:return np.zeros(frames)
    try:
        with wave.open(str(path),'rb') as w:
            rate=w.getframerate();a=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(np.float32)/32768
            if w.getnchannels()>1:a=a.reshape(-1,w.getnchannels()).mean(axis=1)
        values=[]
        for i in range(frames):
            x=a[int(i*rate/fps):int((i+1)*rate/fps)]
            values.append(float(np.sqrt(np.mean(x*x))) if len(x) else 0)
        arr=np.asarray(values);scale=max(.02,float(np.percentile(arr,85)));return np.clip(arr/scale,0,1)
    except Exception:return np.zeros(frames)

def preview_image(scene,index,seed,w,h,path):
    scene_obj=Scene(scene,index,seed,w,h);scene_obj.frame(.5,4,.4).save(path,quality=94)

def render_clip(scene,index,seed,w,h,fps,frames,audio_path,out,ffmpeg='ffmpeg'):
    # Render frames directly, not a slideshow or Ken Burns. No external video model.
    scene_obj=Scene(scene,index,seed,w,h); amps=audio_amplitude(audio_path,frames,fps)
    cmd=[ffmpeg,'-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r',str(fps),'-i','pipe:0','-an','-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuv420p','-threads','2',str(out)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
        try:
            for i in range(frames):
                img=scene_obj.frame(i/fps,frames/fps,float(amps[i]));proc.stdin.write(img.tobytes())
            proc.stdin.close()
            error=proc.stderr.read().decode('utf-8','replace')
            if proc.wait():raise RuntimeError('Falha no encoder 3D: '+error[-600:])
        except BaseException:
            if proc.poll() is None:proc.kill()
            proc.wait();raise
