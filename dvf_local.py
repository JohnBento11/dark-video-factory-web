"""Motor autônomo DVF: sem API obrigatória; Gemini/Ollama/Piper opcionais."""
from __future__ import annotations
import argparse, base64, hashlib, json, math, os, random, re, shutil, subprocess, sys, time, urllib.request, urllib.error, uuid, wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
def load_env():
    p=ROOT/'.env'
    if p.exists():
        for line in p.read_text(encoding='utf-8-sig').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k,v=line.split('=',1); os.environ.setdefault(k.strip(),v.strip().strip('"\''))
load_env()
WORK=Path(os.getenv('DVF_WORKSPACE_DIR',str(ROOT/'workspace'))).expanduser().resolve()
FF=os.getenv('DVF_FFMPEG','ffmpeg'); FP=os.getenv('DVF_FFPROBE','ffprobe')
STAGES=['analysis','script','voice','visual','render','summary']
def atomic(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_suffix(p.suffix+'.tmp'); t.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8'); t.replace(p)
def read(p): return json.loads(p.read_text(encoding='utf-8'))
def log(s): print(s,flush=True)
def run(cmd,cwd=None,timeout=900,input=None):
    p=subprocess.run([str(x) for x in cmd],cwd=cwd,input=input,capture_output=True,timeout=timeout)
    if p.returncode: raise RuntimeError(p.stderr.decode('utf-8','replace')[-2400:] or f'Código {p.returncode}')
    return p.stdout
def ff(*args,cwd=None): return run([FF,'-hide_banner','-loglevel','error','-y','-threads','2','-filter_threads','2',*args],cwd=cwd)
def probe(p):
    return json.loads(run([FP,'-v','error','-show_streams','-show_format','-of','json',p],timeout=60))
def duration(p): return float(probe(p)['format']['duration'])
def valid_video(p):
    try:
        q=probe(p); return p.stat().st_size>1000 and float(q['format']['duration'])>0 and {'video','audio'} <= {s['codec_type'] for s in q['streams']}
    except Exception: return False
def valid_wav(p):
    try:
        with wave.open(str(p)) as w: return w.getnframes()>0
    except Exception: return False
def digest(obj): return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def file_sig(p):
    if not p: return None
    p=Path(p); s=p.stat(); return [str(p.resolve()),s.st_size,s.st_mtime_ns]
def http_json(url,body,headers=None,timeout=180):
    req=urllib.request.Request(url,json.dumps(body).encode(),{'Content-Type':'application/json',**(headers or {})})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req,timeout=timeout) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429,500,502,503,504) or attempt==2:
                detail = ''
                try:
                    payload = json.loads(e.read(8192))
                    status = str(payload.get('error', {}).get('status', ''))
                    if re.fullmatch(r'[A-Z_]{1,60}', status): detail = ' (' + status + ')'
                except Exception: pass
                raise RuntimeError(f'Serviço retornou HTTP {e.code}{detail}; confira configuração e cotas.') from None
        except (TimeoutError, urllib.error.URLError) as e:
            if attempt==2: raise RuntimeError('Serviço indisponível; confira conexão e tente retomar.') from None
        time.sleep(2**attempt*3)
def llm(provider,prompt,frames=()):
    if provider=='gemini':
        key=os.getenv('GEMINI_API_KEY')
        if not key: raise RuntimeError('Configure GEMINI_API_KEY no .env.')
        model=os.getenv('DVF_TEXT_MODEL','gemini-3.1-flash-lite')
        if not re.fullmatch(r'[a-zA-Z0-9_.-]+',model): raise ValueError('Modelo Gemini inválido')
        parts=[{'text':prompt}]+[{'inlineData':{'mimeType':'image/jpeg','data':base64.b64encode(p.read_bytes()).decode()}} for p in frames]
        data=http_json(f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',{'contents':[{'parts':parts}],'generationConfig':{'responseMimeType':'application/json'}},{'x-goog-api-key':key})
        raw=''.join(x.get('text','') for x in data['candidates'][0]['content']['parts'])
    elif provider=='ollama':
        data=http_json('http://127.0.0.1:11434/api/generate',{'model':os.getenv('DVF_OLLAMA_MODEL','qwen2.5:3b'),'prompt':prompt,'stream':False,'format':'json'})
        raw=data['response']
    else: raise ValueError('Motor inválido')
    return json.loads(raw)
def analyze(ref,job,provider):
    out={'reference':ref,'style':'documental sombrio, contraste, movimento lento','source':'local','duration':None}
    if ref:
        p=Path(ref)
        q=probe(p); v=next(s for s in q['streams'] if s['codec_type']=='video')
        out.update(duration=float(q['format']['duration']),width=v['width'],height=v['height'],fps=v.get('avg_frame_rate'))
        frames=[]
        for i,fraction in enumerate((.1,.35,.6,.85)):
            dest=job/f'ref_{i}.jpg'
            ff('-ss',str(out['duration']*fraction),'-i',p,'-frames:v','1','-vf','scale=640:-2',dest)
            if dest.exists(): frames.append(dest)
        if frames:
            colors=[]
            for fr in frames:
                with Image.open(fr) as im:
                    sm=im.convert('RGB').resize((32,32)).quantize(colors=4)
                    pal=sm.getpalette()
                    colors.extend(['#%02x%02x%02x'%tuple(pal[i*3:i*3+3]) for _,i in sorted(sm.getcolors(),reverse=True)[:2]])
            out['sampled_palette']=colors
        if provider=='gemini' and frames:
            out['visual_analysis']=llm(provider,'Analise somente estilo visual destes quadros (paleta, iluminação, composição). Não copie cenas, personagens ou roteiro. Responda JSON com style, palette, lighting, camera.',frames)
            out['source']='gemini: quadros amostrados'
    return out
def script_for(idea,n,seconds,provider,style,source_text,animation_mode=False):
    if source_text:
        lines=[x.strip() for x in Path(source_text).read_text(encoding='utf-8-sig').splitlines() if x.strip()]
        if not lines: raise ValueError('Roteiro fornecido vazio')
        return {'title':idea,'source':'roteiro fornecido','scenes':[{'narration':x,'visual':x} for x in lines]}
    if provider!='basic':
        prompt=f"""Crie roteiro original em português brasileiro, tema: {idea}.
Estilo visual, não copiar conteúdo: {json.dumps(style,ensure_ascii=False)}.
Exatamente {n} cenas, duração total aproximada {seconds}s, abertura forte, desenvolvimento e desfecho.
Não invente fatos verificáveis: marque ficção ou hipótese claramente quando necessário.
Cada cena narração fluida (total de cerca de {max(20,round(seconds*2.3))} palavras) e descrição visual cinematográfica concreta em inglês, sem textos na imagem.
JSON estrito: {{"title":"...","scenes":[{{"narration":"...","visual":"..."}}]}}."""
        if animation_mode=='animation3d':
            prompt += '\nPara cada cena, acrescente "setting" (lighthouse, forest, city, interior, desert, space, mountain ou ocean) e "action" (walk, run, point, talk, discover, look ou idle). Escolha um cenário e ação coerentes com a narração; alterne ações e enquadramentos. O mesmo personagem original aparece em todas as cenas.'
        if animation_mode=='cinematic3d':
            prompt += '\nDIREÇÃO CINEMATOGRÁFICA: a narração é voz em off. Use "setting" (lighthouse, forest, city, interior, desert, space, mountain ou ocean). Não force a presença do protagonista em todos os planos. Não deixe o personagem parado falando para a câmera. Cada cena deve representar uma ação física diferente e, sempre que fizer sentido, um cenário diferente do anterior. Adicione "prop" (compass, key, map, lantern, chest, device) e "shots" (array de 2 a 3 objetos com "framing": establishing, tracking, detail, reveal, reaction, overhead ou silhouette; "action": walk, run, chase, approach, escape, point, discover, inspect, pick_up, open, look, reaction, signal ou idle). Alterne plano geral, ação, detalhe de objeto e revelação; evite repetir enquadramentos e ações consecutivos. Inclua ao menos um plano sem personagem em primeiro plano. Faça o conteúdo visual acompanhar os acontecimentos específicos da história.'
        data=llm(provider,prompt)
        if not isinstance(data,dict) or len(data.get('scenes',[]))!=n: raise ValueError('IA retornou quantidade de cenas incorreta')
        for s in data['scenes']:
            if not isinstance(s,dict) or not all(isinstance(s.get(k),str) and s[k].strip() for k in ('narration','visual')): raise ValueError('Cena inválida')
        data['source']=provider; return data
    templates=[
        f'E se tudo o que você imagina sobre {idea} estivesse incompleto?',
        'Antes de tirar conclusões, observe os detalhes. Uma pequena pista pode mudar toda a interpretação.',
        'Esta é uma exploração imaginativa. Pense em um cenário em que o inesperado altera a ordem das coisas.',
        'O que parece simples, à primeira vista, pode esconder perguntas mais profundas.',
        'Imagine as consequências. Cada nova perspectiva abre caminhos diferentes para entender a história.',
        'No fim, a curiosidade importa mais do que uma resposta apressada. O que você investigaria primeiro?']
    return {'title':idea,'source':'template genérico; não é roteiro factual','scenes':[{'narration':templates[round(i*(len(templates)-1)/(n-1))],'visual':f'{idea} — atmosfera documental escura, cena {i+1}'} for i in range(n)]}
def voice(text,dest,engine):
    raw=dest.with_name(dest.stem+'_raw.wav')
    if engine=='piper':
        model=os.getenv('DVF_PIPER_MODEL','')
        if not model or not Path(model).is_file(): raise RuntimeError('Aponte DVF_PIPER_MODEL para um modelo pt_BR .onnx instalado.')
        run([os.getenv('DVF_PIPER_BIN','piper'),'--model',model,'--output_file',raw],input=text.encode('utf-8'))
    elif engine=='system' and os.name=='nt':
        ps=dest.with_suffix('.ps1')
        ps.write_text("""param([string]$Out)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like 'pt*' } | Select-Object -First 1
if (-not $v) { throw 'Instale uma voz portuguesa no Windows ou use Piper.' }
$s.SelectVoice($v.VoiceInfo.Name)
$s.SetOutputToWaveFile($Out)
$s.Speak([Console]::In.ReadToEnd())
$s.Dispose()
""",encoding='utf-8-sig')
        # PowerShell reads redirected UTF-8 via explicit console encoding.
        content=ps.read_text(encoding='utf-8-sig').replace('Add-Type','[Console]::InputEncoding = [System.Text.Encoding]::UTF8\nAdd-Type',1)
        ps.write_text(content,encoding='utf-8-sig')
        run(['powershell','-NoProfile','-ExecutionPolicy','Bypass','-File',ps,'-Out',raw],input=text.encode('utf-8'))
    elif engine=='system':
        exe=shutil.which('espeak-ng') or shutil.which('espeak')
        if not exe: raise RuntimeError('Instale espeak-ng (pt-br) ou Piper.')
        run([exe,'-v','pt-br','-w',raw,text])
    elif engine=='edge':
        import asyncio, edge_tts
        mp3=dest.with_suffix('.mp3')
        asyncio.run(edge_tts.Communicate(text,os.getenv('DVF_VOICE','pt-BR-AntonioNeural')).save(str(mp3)))
        raw=mp3
    elif engine=='flite-test':
        txt=dest.with_suffix('.txt'); txt.write_text(text,encoding='utf-8')
        ff('-f','lavfi','-i',f'flite=textfile={txt.name}:voice=slt',raw.name,cwd=dest.parent)
    else: raise ValueError('Voz desconhecida')
    ff('-i',raw,'-ar','48000','-ac','1','-c:a','pcm_s16le',dest)
    raw.unlink(missing_ok=True)
def artwork(out,w,h,seed,visual):
    rng=random.Random(seed); W=540 if w<h else 960; H=960 if w<h else 540
    rgb=Image.new('RGB',(W,H)); d=ImageDraw.Draw(rgb)
    palette=rng.choice([(16,36,49),(41,26,49),(48,34,20),(22,42,39)])
    for y in range(H):
        f=y/H; d.line((0,y,W,y),fill=tuple(int(c*(.4+.9*math.sin(f*math.pi))) for c in palette))
    glow=Image.new('RGB',(W,H)); g=ImageDraw.Draw(glow); x=rng.randint(W//4,3*W//4); y=rng.randint(H//6,H//2); r=W//4
    g.ellipse((x-r,y-r,x+r,y+r),fill=tuple(min(160,c*3) for c in palette))
    glow=glow.filter(ImageFilter.GaussianBlur(W//9)); from PIL import ImageChops
    rgb=ImageChops.add(rgb,glow); d=ImageDraw.Draw(rgb)
    for layer in range(4):
        base=int(H*(.58+layer*.10)); pts=[(-20,H)]
        for x in range(-20,W+45,40): pts.append((x,base-rng.randint(0,H//10)))
        pts.extend([(W+40,H),(-20,H)])
        d.polygon(pts,fill=tuple(max(4,int(c*(.60-layer*.12))) for c in palette))
    for _ in range(220):
        x,y=rng.randrange(W),rng.randrange(H); a=rng.randrange(12,50); d.point((x,y),fill=(a,a,a))
    rgb.resize((w,h),Image.Resampling.LANCZOS).save(out,quality=94)
def pollinations(out,prompt,seed,w,h):
    from urllib.parse import quote, urlencode
    import io
    key=os.getenv('POLLINATIONS_API_KEY','')
    if not key: raise RuntimeError('Configure POLLINATIONS_API_KEY no servidor.')
    model=os.getenv('DVF_POLLINATIONS_MODEL','black-forest-labs/flux.1-schnell')
    genw,genh=(576,1024) if w<h else (1024,576)
    url='https://gen.pollinations.ai/image/'+quote(prompt[:1500],safe='')+'?'+urlencode({'model':model,'seed':seed,'width':genw,'height':genh})
    req=urllib.request.Request(url,headers={'Authorization':'Bearer '+key})
    for i in range(3):
        try:
            with urllib.request.urlopen(req,timeout=120) as r:
                blob=r.read(20*1024*1024+1)
                if len(blob)>20*1024*1024: raise RuntimeError('Imagem excedeu limite.')
            with Image.open(io.BytesIO(blob)) as im:
                im.convert('RGB').resize((w,h),Image.Resampling.LANCZOS).save(out,quality=94)
            return
        except urllib.error.HTTPError as e:
            if e.code not in (429,500,502,503,504) or i==2: raise RuntimeError(f'Pollinations HTTP {e.code}; verifique chave/cota.') from None
        except (TimeoutError,urllib.error.URLError):
            if i==2: raise RuntimeError('Pollinations indisponível.') from None
        time.sleep(5*(i+1))
def comfy(out,prompt,seed,w,h):
    template=Path(os.getenv('DVF_COMFYUI_TEMPLATE',str(ROOT/'examples/comfyui-studio.json')))
    workflow=read(template)
    if '__PROMPT__' not in json.dumps(workflow): raise ValueError('Workflow precisa conter o placeholder __PROMPT__.')
    genw,genh=(512,896) if w<h else (896,512)
    def subst(x):
        if isinstance(x,dict): return {k:subst(v) for k,v in x.items()}
        if isinstance(x,list): return [subst(v) for v in x]
        if isinstance(x,str): return {'__PROMPT__':prompt,'__SEED__':seed,'__WIDTH__':genw,'__HEIGHT__':genh}.get(x,x)
        return x
    base='http://127.0.0.1:8188'
    pid=http_json(base+'/prompt',{'prompt':subst(workflow)})['prompt_id']
    for _ in range(300):
        with urllib.request.urlopen(base+'/history/'+pid,timeout=20) as r: history=json.load(r)
        if pid in history:
            entry=history[pid]
            for v in entry.get('outputs',{}).values():
                for img in v.get('images',[]):
                    from urllib.parse import urlencode
                    with urllib.request.urlopen(base+'/view?'+urlencode({k:img[k] for k in ('filename','subfolder','type')}),timeout=60) as r:
                        import io
                        Image.open(io.BytesIO(r.read())).convert('RGB').resize((w,h),Image.Resampling.LANCZOS).save(out,quality=94); return
            raise RuntimeError('ComfyUI terminou sem imagens')
        time.sleep(2)
    raise TimeoutError('ComfyUI excedeu o prazo')
def stamp(t):
    cs=round(t*100); return f'{cs//360000}:{cs//6000%60:02d}:{cs//100%60:02d}.{cs%100:02d}'
def srt_stamp(t):
    ms=round(t*1000); return f'{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}'
def captions(scenes,lengths,w,h,job):
    ass=f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,{int(min(w,h)*.063)},&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,1,2,70,70,{int(h*.20)},1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    srt=[]; offset=0
    for scene,length in zip(scenes,lengths):
        words=scene['narration'].split(); step=length/max(1,len(words))
        for start in range(0,len(words),3):
            chunk=words[start:start+3]; a=offset+start*step; b=offset+(start+len(chunk))*step
            sanitized=[re.sub(r'[{}\\\r\n]','',x.upper()) for x in chunk]
            for i,word in enumerate(sanitized):
                line=' '.join(('{\\c&H00FFFF&}'+x+'{\\c&HFFFFFF&}') if j==i else x for j,x in enumerate(sanitized))
                ass+=f'Dialogue: 0,{stamp(a+i*step)},{stamp(a+(i+1)*step)},Default,,0,0,0,,{line}\n'
            srt.append(f'{len(srt)+1}\n{srt_stamp(a)} --> {srt_stamp(b)}\n{" ".join(chunk)}\n')
        offset+=length
    (job/'captions.ass').write_text(ass,encoding='utf-8'); (job/'captions.srt').write_text('\n'.join(srt),encoding='utf-8')
def render(job,scenes,w,h,fps,music,lengths,image_mode="procedural",seed=424242):
    frames=0; elapsed=0; clips=[]
    for i,length in enumerate(lengths):
        elapsed+=length; end=round(elapsed*fps); n=max(1,end-frames); frames=end
        clip=job/f'clip_{i:03}.mp4'; temp=job/f'clip_{i:03}.tmp.mp4'
        if image_mode=='cinematic3d':
            from cinematic_renderer import render_clip
            render_clip(scenes[i],i,seed+i,w,h,fps,n,job/f'voice_{i:03}.wav',temp,FF)
        elif image_mode=='animation3d':
            from scene_3d import render_clip
            render_clip(scenes[i],i,seed+i,w,h,fps,n,job/f'voice_{i:03}.wav',temp,FF)
        else:
            ff('-i',job/f'image_{i:03}.jpg','-vf',f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},zoompan=z='1+0.07*on/{max(1,n-1)}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={n}:s={w}x{h}:fps={fps},setsar=1,format=yuv420p",'-frames:v',str(n),'-c:v','libx264','-preset','fast','-crf','20',temp)
        temp.replace(clip); clips.append(clip)
        log(f'Render {i+1}/{len(scenes)}')
    (job/'video_concat.txt').write_text(''.join(f"file '{p.name}'\n" for p in clips),encoding='utf-8')
    (job/'audio_concat.txt').write_text(''.join(f"file 'voice_{i:03}.wav'\n" for i in range(len(scenes))),encoding='utf-8')
    ff('-f','concat','-safe','0','-i','video_concat.txt','-c','copy','silent.mp4',cwd=job)
    ff('-f','concat','-safe','0','-i','audio_concat.txt','-c:a','pcm_s16le','narration.wav',cwd=job)
    args=['-i','silent.mp4','-i','narration.wav']
    if music:
        args+=['-stream_loop','-1','-i',music,'-filter_complex','[1:a]asplit=2[v][side];[2:a]volume=0.20[m];[m][side]sidechaincompress=threshold=0.03:ratio=8[duck];[v][duck]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]','-map','0:v','-map','[a]']
    else: args+=['-map','0:v','-map','1:a','-af','loudnorm=I=-14:TP=-1.5:LRA=11']
    ff(*args,'-vf','ass=captions.ass','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k','-ar','48000','-t',str(sum(lengths)),'-movflags','+faststart','final.tmp.mp4',cwd=job)
    temp=job/'final.tmp.mp4'
    if not valid_video(temp): raise RuntimeError('MP4 inválido')
    temp.replace(job/'final.mp4')
def execute(a):
    WORK.mkdir(parents=True,exist_ok=True)
    if a.resume:
        job=Path(a.resume).resolve(); state=read(job/'local_state.json'); params=state['params']
    else:
        if not a.idea: raise ValueError('Informe --idea')
        if not 5 <= a.seconds <= 3600: raise ValueError('Duração alvo deve estar entre 5 e 3600 segundos.')
        job=Path(a.job_dir).resolve() if a.job_dir else WORK/f'local_{time.strftime("%Y%m%d_%H%M%S")}_{uuid.uuid4().hex[:6]}'
        job.mkdir(parents=True,exist_ok=True)
        if (job/'local_state.json').exists(): raise ValueError('Job existe; use --resume')
        params={k:getattr(a,k) for k in ('idea','reference','provider','voice','images','scenes','seconds','orientation','fps','resolution','music','script_file','seed')}
        for k in ('reference','music','script_file'):
            if params[k]: params[k]=str(Path(params[k]).expanduser().resolve())
        state={'params':params,'stages':{},'status':'created'}
    lock=job/'local.lock'
    try: fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY); os.write(fd,str(os.getpid()).encode()); os.close(fd)
    except FileExistsError: raise RuntimeError(f'Job bloqueado: {lock}. Remova apenas se nenhum processo estiver usando o job.')
    def stage(name,signature,valid,fn):
        key=digest(signature)
        try: cached=state['stages'].get(name)==key and valid()
        except Exception: cached=False
        state.update(status='running',current_stage=name); atomic(job/'local_state.json',state)
        log(f'[{STAGES.index(name)+1}/6] {name}'+(' (cache)' if cached else ''))
        if not cached:
            for s in STAGES[STAGES.index(name):]: state['stages'].pop(s,None)
            atomic(job/'local_state.json',state); fn(); state['stages'][name]=key; atomic(job/'local_state.json',state)
    try:
        p=params; provider=p['provider']; w,h=(p['resolution'],p['resolution']*16//9) if p['orientation']=='vertical' else (p['resolution']*16//9,p['resolution'])
        w-=w%2; h-=h%2
        stage('analysis',[file_sig(p['reference']),provider,os.getenv('DVF_TEXT_MODEL')],lambda:isinstance(read(job/'blueprint.json'),dict),lambda:atomic(job/'blueprint.json',analyze(p['reference'],job,provider)))
        style=read(job/'blueprint.json')
        stage('script',[p['idea'],p['scenes'],p['seconds'],provider,style,file_sig(p['script_file']),os.getenv('DVF_OLLAMA_MODEL'),os.getenv('DVF_TEXT_MODEL'),p['images'] if p['images'] in ('animation3d','cinematic3d') else False],lambda:bool(read(job/'script.json')['scenes']),lambda:atomic(job/'script.json',script_for(p['idea'],p['scenes'],p['seconds'],provider,style,p['script_file'],p['images'] if p['images'] in ('animation3d','cinematic3d') else False)))
        script=read(job/'script.json'); scenes=script['scenes']; n=len(scenes)
        def voices():
            for i,s in enumerate(scenes):
                log(f'Voz {i+1}/{n}'); voice(s['narration'],job/f'voice_{i:03}.wav',p['voice'])
        stage('voice',[scenes,p['voice'],os.getenv('DVF_PIPER_MODEL'),os.getenv('DVF_VOICE')],lambda:all(valid_wav(job/f'voice_{i:03}.wav') for i in range(n)),voices)
        lengths=[duration(job/f'voice_{i:03}.wav') for i in range(n)]
        captions(scenes,lengths,w,h,job)
        def visuals():
            if p['images']=='cinematic3d':
                atomic(job/'storyboard.json',{'engine':'Blender','scenes':scenes});log('Storyboard 3D cinematográfico preparado.');return
            for i,s in enumerate(scenes):
                log(f'Imagem {i+1}/{n}'); out=job/f'image_{i:03}.jpg'; sd=p['seed']+i
                if p['images']=='animation3d':
                    from scene_3d import preview_image
                    preview_image(s,i,sd,w,h,out)
                elif p['images']=='pollinations': pollinations(out,s['visual'],sd,w,h)
                elif p['images']=='comfyui': comfy(out,s['visual'],sd,w,h)
                else: artwork(out,w,h,sd+int(digest(s['visual'])[:6],16),s['visual'])
        def images_ok():
            if p['images']=='cinematic3d':return (job/'storyboard.json').is_file()
            try:
                for i in range(n):
                    with Image.open(job/f'image_{i:03}.jpg') as img: img.verify()
                return True
            except Exception: return False
        stage('visual',[scenes,p['images'],p['seed'],w,h,os.getenv('DVF_COMFYUI_TEMPLATE'),'cinema-v1' if p['images']=='cinematic3d' else 'motion3d-v1' if p['images']=='animation3d' else None],images_ok,visuals)
        stage('render',[state['stages']['voice'],state['stages']['visual'],w,h,p['fps'],file_sig(p['music']),[os.getenv('DVF_CINEMA_NATIVE_FPS','12'),os.getenv('DVF_CINEMA_MAX_SHORT_SIDE','1080'),'cinema-v1'] if p['images']=='cinematic3d' else None],lambda:valid_video(job/'final.mp4'),lambda:render(job,scenes,w,h,p['fps'],p['music'],lengths,p['images'],p['seed']))
        summary={'title':script.get('title',p['idea']),'duration':duration(job/'final.mp4'),'resolution':f'{w}x{h}','fps':p['fps'],'scenes':n,'script_source':script.get('source'),'image_source':p['images'],'caption_timing':'aproximado por palavra','final':str(job/'final.mp4')}
        if p['images']=='cinematic3d':
            manifests=[]; encodings=[]
            for i in range(n):
                try:
                    manifests.append(read(job/f'cinematic_{i:03}'/'shots.json'))
                    encodings.append(read(job/f'cinematic_{i:03}'/'signature.json'))
                except Exception:pass
            summary['shot_count']=sum(len(m.get('shots',[])) for m in manifests)
            summary['shot_plan']=manifests
            summary['cinematic_encoding']=encodings
        stage('summary',summary,lambda:isinstance(read(job/'job_summary.json'),dict),lambda:atomic(job/'job_summary.json',summary))
        state.update(status='completed',current_stage='summary',final_video=str(job/'final.mp4')); state.pop('error',None); atomic(job/'local_state.json',state); log(str(job/'final.mp4'))
    except BaseException as e:
        state.update(status='interrupted' if isinstance(e,KeyboardInterrupt) else 'failed',error=str(e)); atomic(job/'local_state.json',state); raise
    finally: lock.unlink(missing_ok=True)
def parser():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--idea'); a.add_argument('--reference'); a.add_argument('--resume'); a.add_argument('--job-dir')
    a.add_argument('--provider',choices=['basic','ollama','gemini'],default='basic')
    a.add_argument('--voice',choices=['system','piper','edge','flite-test'],default='system')
    a.add_argument('--images',choices=['procedural','comfyui','pollinations','animation3d','cinematic3d'],default='procedural')
    a.add_argument('--scenes',type=int,choices=range(3,31),default=6); a.add_argument('--seconds',type=int,default=60)
    a.add_argument('--resolution',type=int,choices=[360,720,1080],default=1080)
    a.add_argument('--orientation',choices=['vertical','horizontal'],default='vertical'); a.add_argument('--fps',type=int,choices=[24,30,60],default=30)
    a.add_argument('--music'); a.add_argument('--script-file'); a.add_argument('--seed',type=int,default=424242)
    return a
if __name__=='__main__':
    try: execute(parser().parse_args())
    except KeyboardInterrupt: sys.exit(130)
    except Exception as e: log(f'ERRO: {e}'); sys.exit(1)

