"""Host-side Blender orchestration, resumable frame renders and MP4 encoding."""
from __future__ import annotations
import hashlib, json, math, os, re, shutil, subprocess, time
from pathlib import Path
VERSION="cinema-v1"
ROOT=Path(__file__).resolve().parent
def _key(d):return hashlib.sha256(json.dumps(d,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def _write(p,obj):
    t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8');t.replace(p)
def _valid_clip(path,ffprobe='ffprobe'):
    if not path.is_file() or path.stat().st_size<1000:return False
    try:
        p=subprocess.run([ffprobe,'-v','error','-select_streams','v:0','-show_entries','stream=codec_name','-of','csv=p=0',str(path)],capture_output=True,timeout=20)
        return p.returncode==0 and b'h264' in p.stdout
    except Exception:return False
def render_clip(scene,index,seed,w,h,fps,frames,audio_path,out,ffmpeg='ffmpeg'):
    """Native 12 or 15 fps geometry, interpolated/encoded to requested output FPS."""
    out=Path(out);folder=out.parent/f'cinematic_{index:03d}';folder.mkdir(parents=True,exist_ok=True)
    # Interactive cloud machines use 12fps native by default; 15/24 optional.
    native=min(fps,max(10,min(30,int(os.getenv('DVF_CINEMA_NATIVE_FPS','12')))))
    # Two extra native frames guarantee temporal interpolation reaches the last output frame.
    n=max(4,math.ceil(frames*native/fps)+2)
    # Full requested resolution by default. A reduced internal height can be set for low-resource hosting.
    cap=int(os.getenv('DVF_CINEMA_MAX_SHORT_SIDE','1080'))
    factor=min(1,cap/min(w,h));rw=max(2,round(w*factor/2)*2);rh=max(2,round(h*factor/2)*2)
    data={'scene':scene,'index':index,'seed':seed,'width':rw,'height':rh,'fps':native,'frames':n,'output':str(folder.resolve())}
    sig=_key([VERSION,scene,index,seed,rw,rh,w,h,n,native,fps,frames])
    marker=folder/'signature.json';previous={}
    try:previous=json.loads(marker.read_text())
    except Exception:pass
    final=out.with_name(out.name.replace('.tmp.mp4','.mp4'))
    if previous.get('signature')==sig and previous.get('complete') and _valid_clip(final,os.getenv('DVF_FFPROBE','ffprobe')):
        shutil.copy2(final,out);print(f'Cinema {index+1}: clipe em cache',flush=True);return
    if previous.get('signature')!=sig:
        for frame in folder.glob('frame_*.png'):frame.unlink()
        _write(marker,{'signature':sig,'complete':False})
    # Resume a contiguous prefix of rendered PNG frames. Partial PNGs are discarded.
    from PIL import Image
    start=1
    while start<=n:
        p=folder/f'frame_{start:04d}.png'
        try:
            with Image.open(p) as im:im.verify()
            start+=1
        except Exception:
            p.unlink(missing_ok=True);break
    if start<=n:
        blender=os.getenv('DVF_BLENDER_BIN','blender')
        if not shutil.which(blender) and not Path(blender).is_file():raise RuntimeError('Blender indisponível no servidor. Selecione 3D leve ou instale Blender.')
        data['start_frame']=start;spec=folder/'job.json';_write(spec,data)
        threads=str(max(1,min(8,int(os.getenv('DVF_BLENDER_THREADS','4')))))
        cmd=[blender,'-b','-noaudio','-t',threads,'--factory-startup','--python',str(ROOT/'blender_motion.py'),'--',str(spec.resolve())]
        if os.name!='nt' and shutil.which('xvfb-run') and not os.getenv('DISPLAY'):
            cmd=['xvfb-run','-a','-s','-screen 0 1280x1024x24',*cmd]
        env={**os.environ,'LIBGL_ALWAYS_SOFTWARE':os.getenv('LIBGL_ALWAYS_SOFTWARE','1'),'OMP_NUM_THREADS':threads}
        print(f'Cinema {index+1}: geometria Blender {rw}x{rh}, {native} fps nativos, {n} quadros, início {start}',flush=True)
        logfile=folder/'blender.log'
        with logfile.open('ab') as log, subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env) as proc:
            try:
                for line in proc.stdout:
                    log.write(line)
                    # Do not emit verbose shader logs to Actions; report actual saved frames.
                    text=line.decode('utf8','replace')
                    m=re.search(r"Saved: .*frame_(\d+)\.png",text)
                    if m and (int(m[1])%15==0 or int(m[1])==n):print(f'Cinema {index+1}: quadro {int(m[1])}/{n}',flush=True)
                code=proc.wait()
                if code:raise RuntimeError(f'Blender falhou (código {code}); consulte {logfile.name}.')
            except BaseException:
                if proc.poll() is None:proc.kill()
                proc.wait();raise
        missing=[i for i in range(1,n+1) if not(folder/f'frame_{i:04d}.png').is_file()]
        if missing:raise RuntimeError(f'Blender não entregou {len(missing)} quadros; primeiro ausente: {missing[0]}')
    # Encode exact frame count and use optical-flow interpolation. Keep cuts protected.
    base=[ffmpeg,'-hide_banner','-loglevel','error','-y','-threads','2','-framerate',str(native),'-i',str(folder/'frame_%04d.png')]
    post=['-frames:v',str(frames),'-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-threads','2',str(out)]
    interp=f'minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1:scd=fdiff:scd_threshold=8,scale={w}:{h}:flags=lanczos,format=yuv420p'
    fallback=f'fps={fps},scale={w}:{h}:flags=lanczos,format=yuv420p'
    res=subprocess.run([*base,'-vf',interp,*post],capture_output=True,timeout=600)
    motion='optical-flow'
    if res.returncode or not _valid_clip(out,os.getenv('DVF_FFPROBE','ffprobe')):
        print('Interpolação óptica indisponível; preservando animação nativa com conversão de FPS.',flush=True)
        res=subprocess.run([*base,'-vf',fallback,*post],capture_output=True,timeout=600);motion='fps-conversion'
        if res.returncode:raise RuntimeError('Falha ao codificar cinema: '+res.stderr.decode('utf8','replace')[-400:])
    # Keep representative frames and distinct shot manifest; reclaim temp space.
    from PIL import Image
    with Image.open(folder/'frame_0001.png') as img:img.convert('RGB').save(folder/'preview.jpg',quality=94)
    _write(marker,{'signature':sig,'complete':True,'native_fps':native,'output_fps':fps,'motion':motion,'render_resolution':f'{rw}x{rh}'})
    for p in folder.glob('frame_*.png'):p.unlink()
