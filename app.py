"""Dark Video Factory Cloud — painel Streamlit, render no servidor."""
from __future__ import annotations
import hmac, json, os, queue, re, shutil, signal, subprocess, sys, tempfile, threading, time, uuid
from pathlib import Path
import streamlit as st

ROOT=Path(__file__).resolve().parent
st.set_page_config(page_title="Dark Video Factory | Cloud",page_icon="◈",layout="wide",initial_sidebar_state="collapsed")
st.markdown("""
<style>
.stApp{background:#0b1018;color:#e6ecf7}
.block-container{max-width:1180px;padding-top:2rem;padding-bottom:4rem}
div[data-testid="stMetric"]{background:#121c2a;border:1px solid #25354a;padding:1rem;border-radius:14px}
div[data-testid="stForm"]{border:1px solid #28364a;background:#101925;border-radius:18px;padding:1.5rem}
.stButton>button,.stDownloadButton>button{border-radius:10px;font-weight:700;min-height:44px}
.stButton>button[kind="primary"]{background:#69e4af;color:#081a13;border:0}
h1,h2,h3{letter-spacing:-.04em}
.hero{padding:28px 30px;border:1px solid #263d43;border-radius:20px;background:radial-gradient(ellipse at 90% 0%,#163b34,#111c29 45%,#101721);margin-bottom:20px}
.hero small{color:#70e7b5;letter-spacing:.19em;font-size:11px;font-weight:800}.hero h1{font-size:clamp(32px,5vw,56px);line-height:1.04;margin:.5rem 0}.hero p{color:#aab8cb;margin:0;font-size:15px}
@media(max-width:640px){.block-container{padding:1.1rem 1rem}.hero{padding:20px}}
</style>
<div class="hero"><small>DVF / CLOUD STUDIO</small><h1>Do tema ao vídeo.</h1><p>Produção assistida por IA, renderização no servidor e exportação MP4.</p></div>
""",unsafe_allow_html=True)
def secret(name,default=''):
    if os.getenv(name): return os.environ[name]
    try:return str(st.secrets.get(name,default))
    except Exception:return default
# Fail closed: no publicly accessible paid API or render queue by default.
access=secret('STUDIO_ACCESS_CODE')
if not access:
    st.warning('Configure STUDIO_ACCESS_CODE nos Secrets da hospedagem para ativar a produção. Não publique o código de acesso no GitHub.')
    st.stop()
if not st.session_state.get('authorized'):
    with st.form('login'):
        code=st.text_input('Código de acesso',type='password')
        ok=st.form_submit_button('Entrar',type='primary')
    if ok:
        if hmac.compare_digest(code,access): st.session_state.authorized=True; st.rerun()
        else: st.error('Código inválido.')
    st.stop()
if st.button('Sair',key='logout'):
    old=st.session_state.get('root')
    if old: shutil.rmtree(old,ignore_errors=True)
    st.session_state.clear(); st.rerun()
@st.cache_resource
def render_lock(): return threading.Lock()
if 'root' not in st.session_state:
    st.session_state.root=tempfile.mkdtemp(prefix='dvf-cloud-')
    st.session_state.jobs=[]
session=Path(st.session_state.root)
gemini=bool(secret('GEMINI_API_KEY')); poll=bool(secret('POLLINATIONS_API_KEY'))
stats=st.columns(3)
stats[0].metric('Projetos',len(st.session_state.jobs))
stats[1].metric('Concluídos',sum(j['status']=='completed' for j in st.session_state.jobs))
stats[2].metric('Gemini', 'Conectado' if gemini else 'Não configurado')
st.subheader('01 / Nova produção')
with st.form('production'):
    ideas=st.text_area('Temas dos vídeos — um por linha',height=100,placeholder='A misteriosa cidade que desapareceu do mapa')
    a,b=st.columns(2)
    provider=a.selectbox('Roteiro',['Gemini IA','Básico (template)'] if gemini else ['Básico (template)'])
    images=b.selectbox('Motor visual',['Cinema 3D (Blender — múltiplos planos)','Animação 3D leve']+(['Pollinations IA'] if poll else [])+['Arte procedural'])
    a,b,c=st.columns(3)
    orientation=a.selectbox('Formato',['Vertical • 9:16','Horizontal • 16:9'])
    resolution=b.selectbox('Resolução',[720,1080,360],format_func=lambda x:f'{x}p')
    fps=c.selectbox('FPS',[30,24,60])
    a,b,c=st.columns(3)
    scenes=a.slider('Cenas',3,15,6)
    seconds=b.slider('Duração-alvo (s)',15,120,60,5)
    voice=c.selectbox('Voz',['Neural Edge','Local eSpeak'])
    reference=st.file_uploader('Vídeo de referência (opcional; analisa até 4 quadros)',type=['mp4','mov','mkv'])
    music=st.file_uploader('Trilha de fundo autorizada (opcional)',type=['mp3','wav','m4a'])
    script=st.text_area('Roteiro próprio (opcional) — uma cena por linha',height=80)
    submit=st.form_submit_button('Adicionar à fila',type='primary',use_container_width=True)
if submit:
    lines=[v.strip() for v in ideas.splitlines() if v.strip()]
    if not lines or len(lines)>5: st.error('Informe entre 1 e 5 temas.')
    elif any(len(line)>400 for line in lines): st.error('Cada tema pode ter até 400 caracteres.')
    elif len(st.session_state.jobs)+len(lines)>15: st.error('Limite de 15 projetos por sessão. Limpe a fila antes.')
    elif script and (len(lines)!=1 or len(script)>10000 or not 1<=len([l for l in script.splitlines() if l.strip()])<=15): st.error('Roteiro próprio: um tema, até 15 cenas e até 10.000 caracteres.')
    elif any(x and x.size>100*1024*1024 for x in (reference,music)): st.error('Cada arquivo deve ter até 100 MB.')
    else:
        for idea in lines:
            d=session/uuid.uuid4().hex; d.mkdir()
            spec={'idea':idea,'provider':'gemini' if provider=='Gemini IA' else 'basic','voice':'edge' if voice=='Neural Edge' else 'system','images':'cinematic3d' if images.startswith('Cinema 3D') else 'animation3d' if images.startswith('Animação 3D') else 'pollinations' if images=='Pollinations IA' else 'procedural','orientation':'vertical' if orientation.startswith('Vertical') else 'horizontal','resolution':resolution,'fps':fps,'scenes':scenes,'seconds':seconds}
            for k,upload in [('reference',reference),('music',music)]:
                if upload:
                    p=d/(k+Path(upload.name).suffix.lower()); p.write_bytes(upload.getvalue()); spec[k]=str(p)
            if script:
                p=d/'input.txt';p.write_text(script,encoding='utf8');spec['script_file']=str(p)
            st.session_state.jobs.append({'dir':str(d),'spec':spec,'status':'queued','error':''})
        st.rerun()
st.caption('Cinema 3D: Blender, iluminação e sombras, múltiplos planos por cena, ações e objetos. Render mais demorado, sem créditos de imagem. O motor leve continua disponível.')
st.subheader('02 / Linha de produção')
if not st.session_state.jobs: st.info('Nenhum projeto na fila. Crie o primeiro acima.')
else:
    st.dataframe([{'Projeto':j['spec']['idea'],'Formato':j['spec']['orientation'],'Status':j['status']} for j in st.session_state.jobs],hide_index=True,use_container_width=True)
    controls=st.columns(3)
    start=controls[0].button('Iniciar fila',type='primary',use_container_width=True)
    retry=controls[1].button('Retomar falhas',use_container_width=True)
    clear=controls[2].button('Limpar fila e arquivos',use_container_width=True)
    if clear:
        shutil.rmtree(session,ignore_errors=True); session.mkdir(); st.session_state.jobs=[];st.rerun()
    if retry:
        for j in st.session_state.jobs:
            if j['status'] in ('failed','running'):j['status']='queued'
        st.rerun()
    if start:
        lock=render_lock()
        if not lock.acquire(blocking=False):st.warning('O servidor está renderizando outro vídeo. Tente novamente em instantes.')
        else:
            try:
                for j in st.session_state.jobs:
                    if j['status']!='queued':continue
                    j['status']='running'; d=Path(j['dir']); destination=d/'output'
                    cmd=[sys.executable,'-u',str(ROOT/'dvf_local.py')]
                    if (destination/'local_state.json').exists():
                        cmd+=['--resume',str(destination)]
                    else:
                        cmd+=['--job-dir',str(destination)]
                        for k,v in j['spec'].items():cmd+=['--'+k.replace('_','-'),str(v)]
                    env={**os.environ,'PYTHONUTF8':'1','GEMINI_API_KEY':secret('GEMINI_API_KEY'),'POLLINATIONS_API_KEY':secret('POLLINATIONS_API_KEY'),'DVF_TEXT_MODEL':secret('DVF_TEXT_MODEL','gemini-3.1-flash-lite')}
                    with st.status(j['spec']['idea'],expanded=True) as status:
                        progress=st.progress(0); log=st.empty()
                        try:
                            proc=subprocess.Popen(cmd,cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',start_new_session=True)
                            messages=queue.Queue()
                            def drain():
                                for line in proc.stdout:messages.put(line.rstrip())
                                messages.put(None)
                            threading.Thread(target=drain,daemon=True).start()
                            deadline=time.monotonic()+1500; lines=[]
                            try:
                                while True:
                                    if time.monotonic()>deadline: raise TimeoutError('O job excedeu 25 minutos.')
                                    try: line=messages.get(timeout=.4)
                                    except queue.Empty: continue
                                    if line is None:break
                                    lines.append(line);log.code('\n'.join(lines[-12:]),language=None)
                                    m=re.search(r'\[([1-6])/6\]',line)
                                    if m:progress.progress((int(m[1])-1)*16)
                                code=proc.wait(timeout=5)
                            finally:
                                if proc.poll() is None:
                                    os.killpg(proc.pid,signal.SIGKILL);proc.wait()
                            if code or not (destination/'final.mp4').exists():raise RuntimeError('Render falhou; consulte as últimas linhas do log.')
                            j['status']='completed';j['error']='';progress.progress(100);status.update(label='Vídeo concluído',state='complete')
                        except Exception as e:
                            (destination/'local.lock').unlink(missing_ok=True);j['status']='failed';j['error']=str(e);status.update(label='Falha — pode retomar',state='error')
                st.success('Fila processada. Confira os vídeos abaixo.')
            finally:lock.release()
    st.subheader('03 / Entregas')
    for i,j in enumerate(st.session_state.jobs):
        p=Path(j['dir'])/'output'/'final.mp4'
        with st.expander(j['spec']['idea'],expanded=j['status']=='completed'):
            if j['status']=='completed' and p.exists():
                st.video(str(p))
                with p.open('rb') as f:st.download_button('Baixar MP4',f,file_name=f'video-{i+1}.mp4',mime='video/mp4',key=f'download-{i}')
            elif j['error']:st.error(j['error'])
            else:st.caption(j['status'])
st.caption('Os arquivos da sessão ficam no armazenamento temporário do servidor; baixe seus vídeos antes de sair. A hospedagem e as APIs podem ter limites/cotas.')

