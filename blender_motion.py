"""Cinematic procedural Blender scenes for Dark Video Factory.
Run exclusively via Blender's Python (-b --python ... -- job.json).
No downloaded models, no video/image API.
"""
from __future__ import annotations
import json, math, random, sys
from pathlib import Path
import bpy
from mathutils import Vector
from math import sin, cos, pi, radians

TAU=2*pi
ARGS=json.loads(Path(sys.argv[sys.argv.index('--')+1]).read_text(encoding='utf8'))
W,H,FPS,N,SEED=map(int,(ARGS['width'],ARGS['height'],ARGS['fps'],ARGS['frames'],ARGS['seed']))
SCENE=ARGS['scene']; INDEX=int(ARGS['index']); OUT=Path(ARGS['output']); OUT.mkdir(parents=True,exist_ok=True)
RNG=random.Random(SEED)
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
for data in bpy.data.materials: bpy.data.materials.remove(data)
sc=bpy.context.scene
engines={e.identifier for e in sc.render.bl_rna.properties['engine'].enum_items}
sc.render.engine='BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in engines else 'BLENDER_EEVEE'
if hasattr(sc,'eevee'):
    ee=sc.eevee
    for k,v in [('taa_render_samples',8),('use_gtao',True),('gtao_distance',3),('gtao_factor',1.25),('use_soft_shadows',True),('use_bloom',True)]:
        if hasattr(ee,k):
            try:setattr(ee,k,v)
            except Exception:pass
sc.render.resolution_x=W;sc.render.resolution_y=H;sc.render.resolution_percentage=100
sc.render.fps=FPS;sc.frame_start=1;sc.frame_end=N
sc.render.image_settings.file_format='PNG';sc.render.image_settings.color_mode='RGB';sc.render.image_settings.color_depth='8'
sc.render.filepath=str(OUT/'frame_')
sc.render.use_file_extension=True
sc.render.film_transparent=False
try:sc.view_settings.view_transform='AgX'
except Exception:pass
sc.view_settings.exposure=.45
sc.world.use_nodes=True
sc.world.node_tree.nodes.get('Background').inputs[0].default_value=(.035,.063,.105,1)
sc.world.node_tree.nodes.get('Background').inputs[1].default_value=.42

def material(name,col,rough=.55,metal=0,emission=None):
    m=bpy.data.materials.new(name);m.diffuse_color=(*col,1);m.use_nodes=True
    p=m.node_tree.nodes.get('Principled BSDF');p.inputs['Base Color'].default_value=(*col,1);p.inputs['Roughness'].default_value=rough;p.inputs['Metallic'].default_value=metal
    if emission:
        for key in ('Emission Color','Emission'):
            if key in p.inputs:p.inputs[key].default_value=(*emission[0],1);break
        if 'Emission Strength' in p.inputs:p.inputs['Emission Strength'].default_value=emission[1]
    return m
MAT={
 'clay':material('Ivory porcelain',(.78,.76,.65),.37),
 'charcoal':material('Charcoal rubber',(.025,.035,.044),.62),
 'teal':material('Deep teal coat',(.035,.23,.25),.48),
 'rust':material('Rust jacket',(.52,.17,.07),.55),
 'navy':material('Midnight blue trousers',(.045,.062,.096),.65),
 'stone':material('Dark basalt',(.105,.15,.18),.8),
 'stone2':material('Slate',(.18,.22,.25),.84),
 'ground':material('Coastal ground',(.11,.16,.18),.93),
 'sand':material('Warm sandstone',(.48,.31,.17),.85),
 'water':material('Deep sea',(.021,.12,.16),.26,.21),
 'wood':material('Walnut',(.22,.12,.06),.65),
 'white':material('Painted plaster',(.65,.67,.61),.48),
 'red':material('Weathered vermilion',(.42,.065,.035),.55),
 'gold':material('Warm brass',(.75,.44,.10),.28,.66),
 'light':material('Warm lantern',(.98,.66,.15),.35,0,((1,.52,.09),3.0)),
 'cyan':material('Cold indicator',(.09,.62,.68),.46,0,((.06,.52,.7),1.4)),
 'paper':material('Weathered parchment',(.76,.68,.45),.8),
 'pine':material('Pine foliage',(.055,.20,.15),.82),
 'pine2':material('Pine tips',(.10,.29,.21),.7)
}
def mat(obj,key):
    obj.data.materials.append(MAT[key] if isinstance(key,str) else key);return obj
def smooth(obj):
    if hasattr(obj.data,'polygons'):
        for p in obj.data.polygons:p.use_smooth=True
    return obj
def bevel(obj,width=.08,segments=3):
    mod=obj.modifiers.new('Soft edges','BEVEL');mod.width=width;mod.segments=segments
    try:obj.modifiers.new('Weighted normals','WEIGHTED_NORMAL')
    except Exception:pass
    return obj
def box(name,p,scale,key,bevel_width=.05,rot=0):
    bpy.ops.mesh.primitive_cube_add(size=2,location=p,rotation=(0,0,rot));o=bpy.context.object;o.name=name;o.scale=scale
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    if bevel_width:bevel(o,bevel_width,3)
    return mat(o,key)
def ball(name,p,scale,key,segments=20,rings=12):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments,ring_count=rings,location=p);o=bpy.context.object;o.name=name;o.scale=scale;return mat(smooth(o),key)
def cylinder(name,p,r,depth,key,r2=None,vertices=32):
    bpy.ops.mesh.primitive_cone_add(vertices=vertices,radius1=r,radius2=r if r2 is None else r2,depth=depth,location=p)
    o=bpy.context.object;o.name=name;mat(o,key);smooth(o)
    if abs(r-(r if r2 is None else r2))<.1:bevel(o,.025,2)
    return o
def empty(name,p=(0,0,0)):
    o=bpy.data.objects.new(name,None);sc.collection.objects.link(o);o.location=p;return o
def torus(name,p,r,minor,key,rotation=(0,0,0)):
    bpy.ops.mesh.primitive_torus_add(major_segments=32,minor_segments=10,location=p,rotation=rotation,major_radius=r,minor_radius=minor)
    return mat(smooth(bpy.context.object),key)
def area(name,position,energy,color,size,target=(0,0,1)):
    d=bpy.data.lights.new(name,'AREA');d.energy=energy;d.color=color;d.shape='DISK';d.size=size
    o=bpy.data.objects.new(name,d);sc.collection.objects.link(o);o.location=position;o.rotation_euler=(Vector(target)-o.location).to_track_quat('-Z','Y').to_euler();return o
def point(name,position,energy,color,radius=.5):
    d=bpy.data.lights.new(name,'POINT');d.energy=energy;d.color=color;d.shadow_soft_size=radius;o=bpy.data.objects.new(name,d);sc.collection.objects.link(o);o.location=position;return o

# Sculpted silhouettes, real lights/shadows and an atmospheric palette.
area('Moon softbox',(-5,-4,7),1200,(.39,.62,1),5,(0,1,1))
area('Amber rim',(4,5,6),1900,(1,.41,.13),4,(0,0,1))
area('Front fill',(2,-5,4),285,(.66,.78,1),4,(0,0,1))
area('Overhead softbox',(0,0,9),380,(.54,.68,1),5,(0,0,0))
setting=str(SCENE.get('setting','')).lower()
if setting not in ('lighthouse','forest','city','interior','desert','space','mountain','ocean'):
    text=(str(SCENE.get('visual',''))+' '+str(SCENE.get('narration',''))).lower()
    setting=next((k for k,words in [('lighthouse',('farol','lighthouse','coast','costa')),('forest',('floresta','forest','tree')),('city',('cidade','city','street')),('interior',('room','interior','casa','sala')),('desert',('desert','deserto','pyramid')),('space',('space','lua','moon','planet')),('ocean',('ocean','mar ','sea '))] if any(w in text for w in words)),'mountain')
groundkey='sand' if setting=='desert' else 'ground'
box('Stage ground',(0,0,-.30),(15,17,.30),groundkey,.18)
# Common path, rocks, grass stubble and ground details.
for i in range(31):
    x=RNG.uniform(-7,7);y=RNG.uniform(-1,12)
    if abs(x)<1.4 and y<5:continue
    o=ball('Rock',(x,y,RNG.uniform(.04,.15)),(RNG.uniform(.13,.48),RNG.uniform(.17,.55),RNG.uniform(.11,.30)),'stone2',12,8);o.rotation_euler=(RNG.random(),0,RNG.random()*pi)
for i in range(8):
    box('Path slab',(0,-2+i*.65,.025),(.60,.24,.035),'stone2',.07,rot=RNG.uniform(-.06,.06))
prop_target=Vector((1.0,2.5,1.0));focus=Vector((0,2,1.8));event=None;moving_light=None;beam=None
if setting=='lighthouse':
    x,y=2.3,4.5
    # Sea and islands beneath a raised cliff; lighthouse has volumetric-looking glass and rotating lamp.
    box('Atlantic surface',(1,11,.03),(18,5,.07),'water',.08)
    for k in range(5):
        island=ball('Distant island',(-6+k*3.1,12+RNG.uniform(0,3),.2),(RNG.uniform(1.2,2.4),1.8,RNG.uniform(.7,1.9)),'stone',16,10)
    moon_mat=material('Soft moon',(.8,.85,.9),.6,0,((.28,.45,.65),1.15))
    ball('Moon',(-3.6,13,8.4),(1.12,1.12,1.12),moon_mat,32,20)
    ball('Cliff base',(x,y,.08),(2.1,1.85,.53),'stone')
    for i in range(7):
        rad=.76-i*.045
        cylinder('Tower stripe',(x,y,.44+.58*i),rad,.59,'white' if i%2==0 else 'red',rad-.045)
    cylinder('Balcony',(x,y,4.43),.74,.18,'charcoal')
    torus('Rail',(x,y,4.59),.66,.037,'gold')
    cyl=cylinder('Lantern room',(x,y,4.77),.48,.60,'light')
    for i in range(12):
        ang=TAU*i/12;cylinder('Lantern mullion',(x+.48*cos(ang),y+.48*sin(ang),4.77),.026,.62,'charcoal',vertices=10)
    cylinder('Roof',(x,y,5.26),.67,.42,'charcoal',.02)
    door=box('Tower door',(x,y-.77,.55),(.30,.07,.51),'wood',.12)
    box('Door lintel',(x,y-.82,1.15),(.43,.1,.095),'stone2',.045)
    for i in range(3):box('Steps',(x,y-1.25-i*.29,.13-i*.02),(.61,.27,.12),'stone2',.065)
    moving_light=point('Beacon',(x,y,4.76),160,(1,.46,.08),.7)
    spot=bpy.data.lights.new('Rotating lighthouse beam','SPOT');spot.energy=650;spot.color=(1,.52,.14);spot.spot_size=.82;spot.spot_blend=.7;spot.shadow_soft_size=.3
    beam=bpy.data.objects.new('Rotating lighthouse beam',spot);sc.collection.objects.link(beam);beam.location=(x,y,4.76)
    for i in range(15):
        xx=RNG.uniform(-5,5);yy=RNG.uniform(6,13)
        o=ball('Sea foam',(xx,yy,.04),(RNG.uniform(.3,1),.07,.035),'white',12,8)
    focus=Vector((x,y,2.4));prop_target=Vector((x,y-.85,.95));event=door
elif setting=='forest':
    for i in range(20):
        x=RNG.choice([-1,1])*RNG.uniform(1.6,7.5);y=RNG.uniform(0,11);h=RNG.uniform(2.4,5.3)
        cylinder('Pine trunk',(x,y,.42*h),.15,.84*h,'wood',vertices=12)
        for j in range(3):cylinder('Pine canopy',(x,y,h*(.53+j*.16)),.87-j*.18,h*.39,'pine' if j<2 else 'pine2',.08,vertices=12)
    box('Cabin',(2.1,4.7,1.05),(1.39,1.0,1.05),'wood',.08)
    roof=box('Cabin roof',(2.1,4.7,2.2),(1.55,1.18,.25),'charcoal',.08);roof.rotation_euler[1]=.13
    event=box('Cabin door',(2.1,3.65,.76),(.35,.09,.76),'charcoal',.04)
    box('Window glow',(2.93,3.64,1.19),(.36,.055,.36),'light',.04)
    point('Cabin lamp',(2.93,3.5,1.19),130,(1,.45,.11),.5)
    focus=Vector((2.1,4,1.25));prop_target=Vector((2.1,3.55,1))
elif setting=='city':
    for i in range(12):
        x= -8+i*1.45;y=6+RNG.uniform(0,2);h=RNG.uniform(2.8,7)
        box('City block',(x,y,h/2),(.64,1.15,h/2),'stone',.075)
        for j in range(1,int(h/.7)):
            for k in (-.22,.22):
                if RNG.random()<.7:box('Window',(x+k,y-1.16,j*.7),(.12,.018,.19),'light' if RNG.random()<.4 else 'cyan',.01)
    for x in (-1.9,1.9):
        cylinder('Lamp post',(x,3,1.45),.055,2.9,'charcoal',vertices=16)
        ball('Streetlight',(x,3,2.92),(.20,.20,.11),'light')
        point('Streetlamp',(x,3,2.85),160,(1,.54,.20),.5)
    event=box('Service door',(2.2,4.8,1.05),(.55,.13,1.05),'charcoal',.08)
    focus=Vector((1.25,5.4,2.3));prop_target=Vector((2.2,4.65,1.05))
elif setting=='interior':
    box('Back wall',(0,5,2.8),(7,.25,2.8),'stone2',.08)
    box('Side wall',(5.5,1,2.8),(.2,4,2.8),'stone',.08)
    box('Desk',(1.5,2.7,.89),(.87,.60,.11),'wood',.075)
    for dx in (-.69,.69):
        for dy in (-.45,.45):box('Desk leg',(1.5+dx,2.7+dy,.42),(.092,.092,.42),'charcoal',.035)
    box('Library shelf',(-2.4,4.7,1.5),(1.35,.30,1.5),'wood',.045)
    for j in range(4):
        box('Shelf',(-2.4,4.33,.5+j*.65),(1.35,.41,.06),'wood',.03)
        for i in range(6):box('Book',(-3.42+i*.37,4.30,.72+j*.65),(.13,.24,.20),'rust' if i%2 else 'teal',.025)
    event=box('Door',(3.6,4.66,1.05),(.55,.08,1.05),'wood',.08)
    focus=Vector((1.5,2.7,1.1));prop_target=Vector((1.5,2.6,1.11))
elif setting=='desert':
    for i in range(5):
        x=-6+i*2.7;y=6+RNG.random()*3;h=RNG.uniform(1.8,4.8)
        o=cylinder('Ancient pyramid',(x,y,h/2),h*.85,h,'sand',.015,vertices=4);o.rotation_euler[2]=pi/4
    box('Stone altar',(1.4,2.5,.55),(.76,.70,.55),'sand',.08)
    focus=Vector((2.3,7,2));prop_target=Vector((1.4,2.5,1.18))
elif setting=='space':
    ball('Planet',(4,12,6),(3,3,3),'sand',32,16)
    for i in range(6):ball('Moon rock',(RNG.uniform(-4,4),RNG.uniform(2,8),.2),(.6,.8,.28),'stone2',10,6)
    cylinder('Research pod',(2.2,4,1.25),.92,2.5,'white')
    ball('Pod dome',(2.2,4,2.50),(.92,.92,.50),'cyan')
    focus=Vector((2.2,4,1.5));prop_target=Vector((1.7,3.3,1.1))
else:
    for i in range(9):
        x=-8+i*2;y=7+RNG.uniform(0,4);h=RNG.uniform(2.3,6)
        o=cylinder('Mountain',(x,y,h*.5),h*.88,h,'stone2',.03,vertices=7);o.rotation_euler[2]=RNG.random()
    box('Ancient plinth',(1.45,2.5,.43),(.65,.66,.43),'stone2',.12)
    focus=Vector((0,6,2));prop_target=Vector((1.45,2.5,1.0))
if event:
    old=event.matrix_world.copy();piv=empty('Door hinge',event.location+Vector((-.32,0,0)));event.parent=piv;event.matrix_world=old;event=piv
# Hero clue: a literal physical prop that changes position/appearance, not a static background.
# Pedestal or tabletop for close-up, near the action path.
clue_pos=Vector((.98,1.65,.85))
box('Clue pedestal',(clue_pos.x,clue_pos.y,.33),(.50,.43,.33),'stone2',.09)
# Scene-specific, original physical props.
prop=str(SCENE.get('prop','')).lower()
if prop not in ('compass','key','map','lantern','chest','device'):
    prop={'lighthouse':'lantern','forest':'map','interior':'chest','city':'key','space':'device','desert':'compass'}.get(setting,'compass')
token=empty('Story prop: '+prop,clue_pos)
needle=None;lid=None
def attach(o):o.parent=token;return o
if prop=='key':
    attach(torus('Key ring',(0,-.10,.08),.12,.035,'gold'))
    attach(box('Key stem',(0,.15,.08),(.038,.22,.025),'gold',.015))
    attach(box('Key tooth',(.07,.29,.08),(.085,.05,.025),'gold',.015))
elif prop=='map':
    attach(box('Parchment',(0,0,.01),(.38,.26,.01),'paper',.035))
    for i in range(5):
        attach(box('Map markings',(-.08+i*.035,-.15+i*.064,.035),(.11,.009,.006),'stone',.005,rot=.25*i))
    attach(box('Map cross',(0.20,-.07,.04),(.065,.013,.006),'red',.005,rot=.7))
    attach(box('Map cross',(.20,-.07,.04),(.065,.013,.006),'red',.005,rot=-.87))
    for side in (-1,1):
        o=cylinder('Map scroll',(side*.34,0,.04),.041,.53,'wood',vertices=20);o.rotation_euler[0]=pi/2;attach(o)
elif prop=='lantern':
    attach(cylinder('Lantern base',(0,0,.01),.21,.10,'gold'))
    attach(cylinder('Lantern glow',(0,0,.23),.14,.32,'light'))
    for j in range(6):
        ang=TAU*j/6;attach(cylinder('Lantern strut',(.16*cos(ang),.16*sin(ang),.23),.015,.34,'charcoal',vertices=8))
    attach(cylinder('Lantern crown',(0,0,.44),.22,.15,'charcoal',.06))
    attach(torus('Lantern handle',(0,0,.53),.13,.025,'gold',(pi/2,0,0)))
elif prop=='chest':
    attach(box('Chest body',(0,0,.12),(.31,.22,.13),'wood',.045))
    attach(box('Chest inside',(0,0,.235),(.24,.15,.035),'light',.03))
    lid=empty('Chest lid hinge',(0,.20,.25));lid.parent=token
    cover=box('Chest lid',(0,-.20,.05),(.33,.23,.085),'wood',.055);cover.parent=lid
    for x0 in (-.22,.22):attach(box('Chest brass bands',(x0,-.222,.12),(.027,.022,.13),'gold',.012))
    attach(box('Chest clasp',(0,-.23,.16),(.063,.025,.063),'gold',.012))
elif prop=='device':
    attach(box('Beveled device',(0,0,.09),(.22,.34,.07),'charcoal',.055))
    attach(box('Device display',(0,0,.166),(.18,.26,.012),'cyan',.025))
    for i in range(3):attach(box('Display signal',(0,-.14+i*.11,.181),(.12,.015,.003),'light',.004))
else:
    attach(cylinder('Artifact body',(0,0,0),.26,.13,'gold'))
    attach(torus('Artifact rim',(0,0,.075),.205,.025,'gold'))
    attach(cylinder('Artifact dial',(0,0,.077),.17,.020,'cyan'))
    needle=attach(box('Artifact needle',(0,0,.10),(.025,.142,.015),'red',.01))
spark=point('Artifact glow',(clue_pos.x,clue_pos.y,1.08),45,(.12,.65,1),.36)
# Floating dust points are mesh spheres, cheap and independently animated.
dust=[]
for i in range(8):
    o=ball('Air particle',(RNG.uniform(-2,2),RNG.uniform(-2,5),RNG.uniform(.3,3.7)),(.023,.023,.023),'light',8,4);dust.append((o,o.location.copy(),RNG.random()*TAU))

class Puppet:
    def __init__(self,name,coat='teal',trim='navy',scale=1):
        self.root=empty(name);self.root.scale=(scale,)*3;self.obj={}
        def add(k,p,s,m):
            o=ball(name+'/'+k,p,s,m,24,16);o.parent=self.root;self.obj[k]=o
        add('body',(0,0,1.42),(.34,.25,.49),coat)
        add('hip',(0,0,.98),(.28,.22,.25),trim)
        add('neck',(0,0,1.91),(.14,.138,.17),'clay')
        add('head',(0,0,2.19),(.34,.32,.39),'clay')
        # Minimal eyes, no animated talking mouth: this is a voice-over story.
        for side in (-1,1):
            add('eye'+str(side),(side*.112,-.30,2.23),(.025,.018,.034),'charcoal')
            add('upperarm'+str(side),(0,0,0),(.105,.105,.3),coat)
            add('forearm'+str(side),(0,0,0),(.092,.092,.25),coat)
            add('hand'+str(side),(0,0,0),(.096,.092,.112),'clay')
            add('thigh'+str(side),(0,0,0),(.126,.126,.30),trim)
            add('shin'+str(side),(0,0,0),(.107,.107,.27),trim)
            add('shoe'+str(side),(0,0,0),(.135,.21,.095),'charcoal')
    def pos(self,k,p,frame):
        o=self.obj[k];o.location=p;o.keyframe_insert('location',frame=frame)
    def bone(self,k,a,b,r,frame):
        a,b=Vector(a),Vector(b);o=self.obj[k];d=b-a
        o.location=(a+b)/2;o.rotation_mode='QUATERNION';o.rotation_quaternion=d.to_track_quat('Z','Y');o.scale=(r,r,max(.035,d.length*.5+r*.24))
        for prop in ('location','rotation_quaternion','scale'):o.keyframe_insert(prop,frame=frame)
    def pose(self,frame,t,progress,action,p,heading,hide=False):
        self.root.location=p;self.root.rotation_euler[2]=heading
        self.root.scale=(0.001,)*3 if hide else (1,)*3
        for prop in ('location','rotation_euler','scale'):self.root.keyframe_insert(prop,frame=frame)
        walk=action in ('walk','run','chase','approach','escape');run=action in ('run','chase','escape')
        phase=t*TAU*(1.7 if run else 1.22);bob=(.06*abs(sin(phase)) if walk else .012*sin(t*3))
        crouch=.27*sin(min(1,progress)*pi/2) if action in ('discover','inspect','pick_up','open') else 0
        for k,p0 in [('body',(0,0,1.42)),('hip',(0,0,.98)),('neck',(0,0,1.91)),('head',(0,0,2.19))]:
            self.pos(k,(p0[0],p0[1]+.10*crouch,p0[2]+bob-crouch),frame)
        for side in (-1,1):
            self.pos('eye'+str(side),(side*.112,-.30+.10*crouch,2.23+bob-crouch),frame)
            s=phase+(pi if side<0 else 0)
            stride=(.34 if run else .21)*sin(s) if walk else .01*sin(t*2+side)
            lift=max(0,cos(s))*(.17 if run else .10) if walk else 0
            hip=(side*.15,0,1.0+bob-crouch);knee=(side*.18,-.11+stride*.48,.54+lift*.3-crouch*.38);ankle=(side*.18,stride,.15+lift)
            self.bone('thigh'+str(side),hip,knee,.119,frame);self.bone('shin'+str(side),knee,ankle,.105,frame);self.pos('shoe'+str(side),(side*.18,stride-.095,.115+lift),frame)
            shoulder=(side*.29,0,1.71+bob-crouch);swing=-stride if walk else 0
            elbow=(side*.39,swing*.55,1.31+bob-crouch)
            hand=(side*.37,swing,1.03+bob-crouch)
            if action in ('point','signal') and side==1:
                elbow=(.53,-.17,1.63+bob);hand=(.80,-.36,1.76+bob+.04*sin(t*4))
            elif action in ('discover','inspect','pick_up','open'):
                elbow=(side*.33,-.20,1.38-crouch);hand=(side*.23,-.49,1.32-crouch+.12*sin(progress*pi))
            elif action=='reaction':
                elbow=(side*.47,-.13,1.47);hand=(side*.40,-.36,1.80+.04*sin(t*4))
            self.bone('upperarm'+str(side),shoulder,elbow,.105,frame);self.bone('forearm'+str(side),elbow,hand,.091,frame);self.pos('hand'+str(side),hand,frame)

hero=Puppet('Explorer','teal');companion=Puppet('Companion','rust')
# Each narration scene becomes 2–3 planned camera shots, with no constant talking figure.
allowed_shots=('establishing','tracking','detail','reveal','reaction','overhead','silhouette')
allowed_actions=('walk','run','point','discover','inspect','pick_up','open','chase','look','reaction','signal','idle','approach','escape')
planned=SCENE.get('shots')
shots=[]
if isinstance(planned,list):
    for shot in planned[:3]:
        if not isinstance(shot,dict):continue
        framing=str(shot.get('framing','')).lower();act=str(shot.get('action','')).lower()
        if framing in allowed_shots:shots.append({'framing':framing,'action':act if act in allowed_actions else 'look'})
if len(shots)<2:
    pairs=[[('establishing','walk'),('tracking','approach'),('detail','inspect')],[('overhead','walk'),('detail','pick_up'),('reaction','reaction')],[('establishing','escape'),('tracking','chase'),('reveal','open')]]
    shots=[{'framing':f,'action':a} for f,a in pairs[INDEX%len(pairs)]]
# Guarantee camera contrast and avoid shot patterns composed entirely of face shots.
if len({x['framing'] for x in shots})<2:shots[0]['framing']='establishing';shots[-1]['framing']='detail'
if N<24:shots=shots[:2]
count=len(shots);cuts=[round(i*N/count)+1 for i in range(count+1)]
shots_meta=[]
for j,shot in enumerate(shots):
    start,end=cuts[j],cuts[j+1]-1
    if end<start:continue
    framing,action=shot['framing'],shot['action']; shots_meta.append({'framing':framing,'action':action,'start_frame':start,'end_frame':end})
    d=bpy.data.cameras.new('Shot '+str(j+1));cam=bpy.data.objects.new('Shot '+str(j+1),d);sc.collection.objects.link(cam)
    marker=sc.timeline_markers.new('CUT '+str(j+1)+' '+framing,frame=start);marker.camera=cam
    if j==0:sc.camera=cam
    # Native framing changes: broad opener, moving medium, macro object, reverse shot.
    d.lens={'establishing':30,'tracking':39,'detail':53,'reveal':34,'reaction':56,'overhead':36,'silhouette':40}[framing]
    d.sensor_width=36;d.clip_end=150
    if framing in ('detail','reaction'):
        d.dof.use_dof=True;d.dof.aperture_fstop=3.6
    for fr in range(start,end+1):
        q=(fr-start)/max(1,end-start);t=(fr-1)/FPS
        travel=Vector((-.95+1.65*q,-.5+2.0*q,0)) if action in ('walk','run','approach','chase','escape') else Vector((.26,.42,0))
        heading=math.atan2(1.65,-2.0) if action in ('walk','run','approach','chase','escape') else math.atan2(.72,-1.23) if action in ('discover','inspect','pick_up','open','point') else -.30
        # Detail isolates the object; establishing uses small silhouettes rather than a close narrator.
        hide=framing=='detail'
        hero.pose(fr,t,q,action,travel,heading,hide)
        second=action in ('chase','signal','escape') or framing in ('establishing','overhead','silhouette')
        companion.pose(fr,t+.45,q,'run' if action in ('chase','escape') else 'walk',travel+Vector((-1.30,-.85,0)),heading+.13,hide or not second)
        token.location=clue_pos+Vector((0,0,.07*sin(t*3)+(.23*q if framing=='detail' else 0)))
        token.rotation_euler=(.18*sin(t*1.7),.20*cos(t*1.4),.7*t);token.keyframe_insert('location',frame=fr);token.keyframe_insert('rotation_euler',frame=fr)
        if needle:
            needle.rotation_euler[2]=TAU*q;needle.keyframe_insert('rotation_euler',frame=fr)
        if lid:
            lid.rotation_euler[0]=-1.2*q if framing=='detail' or action=='open' else 0
            lid.keyframe_insert('rotation_euler',frame=fr)
        spark.data.energy=40+28*sin(t*3)**2;spark.data.keyframe_insert('energy',frame=fr)
        if moving_light:
            moving_light.data.energy=100+120*(.5+.5*sin(t*1.9));moving_light.data.keyframe_insert('energy',frame=fr)
        if beam:
            ang=t*.65;goal=Vector((2.3+8*cos(ang),4.5+8*sin(ang),.2))
            beam.rotation_euler=(goal-beam.location).to_track_quat('-Z','Y').to_euler();beam.keyframe_insert('rotation_euler',frame=fr)
        if event:
            event.rotation_euler[2]=(-.90*q if action=='open' else 0);event.keyframe_insert('rotation_euler',frame=fr)
        for o,b,phase in dust:
            o.location=b+Vector((.13*sin(t*.6+phase),.10*cos(t*.7+phase),.08*sin(t*.9+phase)));o.keyframe_insert('location',frame=fr)
        if framing=='establishing':
            loc=Vector((-5.6+1.1*q,-8+1.4*q,5.3-.38*q));target=Vector((.4,2.0,2.0))
        elif framing=='overhead':
            loc=Vector((-3.0+1.1*q,-4.6,8.5-.7*q));target=Vector((.4,2.1,.7))
        elif framing=='tracking':
            loc=travel+Vector((-3.7+.35*q,-4.6+.55*q,2.55));target=travel+Vector((.1,.4,1.30))
        elif framing=='detail':
            loc=clue_pos+Vector((-1.35+.45*q,-2.6+.25*q,1.05-.20*q));target=token.location+Vector((0,0,.03))
        elif framing=='reaction':
            loc=travel+Vector((1.9-.28*q,-3.0+.25*q,2.38));target=travel+Vector((0,0,1.95))
        elif framing=='silhouette':
            loc=Vector((3.9-1.0*q,-6.6,1.35+.3*q));target=Vector((.5,3.1,1.65))
        else: # reveal: environment/landmark from a moving reverse angle.
            loc=Vector((4.4-1.5*q,-4.7+1.2*q,3.1+.35*q));target=focus
        cam.location=loc;cam.rotation_euler=(target-loc).to_track_quat('-Z','Y').to_euler();cam.keyframe_insert('location',frame=fr);cam.keyframe_insert('rotation_euler',frame=fr)
        if d.dof.use_dof:d.dof.focus_distance=(target-loc).length;d.dof.keyframe_insert('focus_distance',frame=fr)

# Low-amplitude bloom via compositor, only on highlights. Color grading is done via AgX.
sc.use_nodes=True;nodes=sc.node_tree.nodes;nodes.clear();rl=nodes.new('CompositorNodeRLayers');g=nodes.new('CompositorNodeGlare');g.glare_type='FOG_GLOW';g.quality='MEDIUM';g.threshold=1.6;g.size=6
comp=nodes.new('CompositorNodeComposite');sc.node_tree.links.new(rl.outputs['Image'],g.inputs['Image']);sc.node_tree.links.new(g.outputs['Image'],comp.inputs['Image'])
(OUT/'shots.json').write_text(json.dumps({'setting':setting,'prop':prop,'shots':shots_meta,'native_fps':FPS},indent=2),encoding='utf8')
sc.frame_set(1)
if ARGS.get('preview'):
    for k,frame in enumerate(ARGS.get('preview_frames',[1])):
        sc.frame_set(int(frame));sc.render.filepath=str(OUT/('preview.png' if k==0 else f'preview_{k}.png'));bpy.ops.render.render(write_still=True)
else:
    sc.frame_start=max(1,min(N,int(ARGS.get('start_frame',1))));sc.frame_set(sc.frame_start)
    bpy.ops.render.render(animation=True)
