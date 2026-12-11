"""A shared, continuously advancing forecast clock, separate from video position."""
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import json,time,math
import streamlit as st

KST=ZoneInfo('Asia/Seoul')
CLOCK_FIELDS=('clock_mode','clock_start','clock_end','clock_started_ms','clock_offset_s','clock_running','clock_repeat','clock_speed')
CLOCK_SPEEDS=(1,2,5,10,30,60)


def current_speed(cfg):
    value=cfg.get('clock_speed',1)
    return value if value in CLOCK_SPEEDS else 1


def start_epoch():
    if '_sim_clock_started' not in st.session_state:st.session_state['_sim_clock_started']=time.time()
    return st.session_state['_sim_clock_started']


def now():return datetime.now(KST)


def reset():
    # Reset media identity only; forecast time has separate period controls.
    st.session_state['_sim_clock_started']=time.time()
    st.session_state['_sim_clock_generation']=st.session_state.get('_sim_clock_generation',0)+1


def period_elapsed(cfg,wall_ms=None):
    start=datetime.fromisoformat(cfg['clock_start']);end=datetime.fromisoformat(cfg['clock_end'])
    duration=(end-start).total_seconds()
    if duration<=0:raise ValueError('종료 시각은 시작 시각보다 뒤여야 합니다.')
    elapsed=max(0,float(cfg.get('clock_offset_s',0)))
    if cfg.get('clock_running',True):
        elapsed+=max(0,((time.time()*1000 if wall_ms is None else wall_ms)-float(cfg['clock_started_ms']))/1000)*current_speed(cfg)
    return elapsed%duration if cfg.get('clock_repeat',False) else min(duration,elapsed)


def change_speed(cfg,speed,wall_ms=None):
    if speed not in CLOCK_SPEEDS:raise ValueError('배속은 1·2·5·10·30·60 중 선택하세요.')
    if cfg.get('clock_mode')!='period':raise ValueError('기간을 먼저 설정해 주세요.')
    stamp=time.time()*1000 if wall_ms is None else wall_ms
    # Preserve the displayed position before changing its rate.
    elapsed=period_elapsed(cfg,stamp)
    cfg.update(clock_offset_s=elapsed,clock_started_ms=stamp,clock_speed=speed)


def seek_clock(cfg,seconds,wall_ms=None):
    if cfg.get('clock_mode')!='period':raise ValueError('기간을 먼저 설정해 주세요.')
    duration=(datetime.fromisoformat(cfg['clock_end'])-datetime.fromisoformat(cfg['clock_start'])).total_seconds()
    seconds=float(seconds)
    if not math.isfinite(seconds) or duration<=0 or not 0<=seconds<=duration:
        raise ValueError('선택한 기간 안의 시각으로 이동해 주세요.')
    cfg.update(clock_offset_s=seconds,clock_started_ms=time.time()*1000 if wall_ms is None else wall_ms)


def application_now(cfg,wall_ms=None):
    if cfg.get('clock_mode')=='period':
        return datetime.fromisoformat(cfg['clock_start'])+timedelta(seconds=period_elapsed(cfg,wall_ms))
    return datetime.fromtimestamp((time.time()*1000 if wall_ms is None else wall_ms)/1000,KST).replace(tzinfo=None)


def clock_javascript():
    # Dates encode local Korean calendar fields as UTC, matching forecast keys.
    return '''function applicationClock(cfg,wallMs=Date.now()){
 if(cfg.clock_mode==='period'){
  const start=Date.parse(cfg.clock_start+'Z'),end=Date.parse(cfg.clock_end+'Z'),duration=end-start;
  let elapsed=Math.max(0,Number(cfg.clock_offset_s)||0)*1000;
  const speed=[1,2,5,10,30,60].includes(Number(cfg.clock_speed))?Number(cfg.clock_speed):1;
  if(cfg.clock_running!==false)elapsed+=Math.max(0,wallMs-Number(cfg.clock_started_ms))*speed;
  elapsed=cfg.clock_repeat&&duration>0?elapsed%duration:Math.min(duration,elapsed);
  return new Date(start+elapsed);
 }
 return new Date(wallMs+9*3600000);
}'''


def seek_javascript():
    return clock_javascript()+'''
export default function(component){
 const {data:cfg,parentElement,setTriggerValue}=component;
 const slider=parentElement.querySelector('input'),current=parentElement.querySelector('.current');
 const first=Date.parse(cfg.clock_start+'Z'),last=Date.parse(cfg.clock_end+'Z');
 slider.min=0;slider.max=(last-first)/1000;slider.step=1;
 const label=ms=>new Date(ms).toISOString().slice(0,19).replace('T',' ');
 parentElement.querySelector('.start').textContent=label(first);
 parentElement.querySelector('.end').textContent=label(last);
 let dragging=false,pending=false;
 function preview(){current.textContent=label(first+Number(slider.value)*1000);}
 function tick(){if(!dragging&&!pending){slider.value=Math.max(0,Math.min(Number(slider.max),(applicationClock(cfg).getTime()-first)/1000));preview();}}
 slider.onpointerdown=()=>{dragging=true;};
 slider.oninput=()=>{dragging=true;preview();};
 slider.onchange=()=>{dragging=false;pending=true;setTriggerValue('seek',{seconds:Number(slider.value),start:cfg.clock_start,end:cfg.clock_end,nonce:Date.now()+'-'+Math.random()});};
 slider.onpointerup=()=>{dragging=false;};
 slider.onpointercancel=()=>{dragging=false;};
 tick();const timer=setInterval(tick,250);
 return ()=>clearInterval(timer);
}'''


_seek_component=st.components.v2.component('busan.forecast_seek',
    html='<div class="current"></div><input type="range" aria-label="시연 시각 이동"><div class="ends"><span class="start"></span><span class="end"></span></div>',
    css='input{width:100%;accent-color:#1555ef;cursor:pointer}.current{font-size:15px;font-weight:650;font-variant-numeric:tabular-nums}.ends{display:flex;justify-content:space-between;color:#718797;font-size:12px}',
    js=seek_javascript())


def render_seek_bar(cfg,save_clock):
    if cfg.get('clock_mode')!='period' or save_clock is None:return
    result=_seek_component(key='platform_period_seek',data={k:cfg[k] for k in CLOCK_FIELDS if k in cfg},on_seek_change=lambda:None)
    event=result.seek
    if event and event.get('nonce')!=st.session_state.get('_platform_seek_consumed'):
        st.session_state['_platform_seek_consumed']=event.get('nonce')
        if event.get('start')==cfg['clock_start'] and event.get('end')==cfg['clock_end']:
            seek_clock(cfg,event['seconds']);save_clock(cfg);st.rerun()


def clock_frame(cfg,sidebar=False):
    return ('<!doctype html><html lang="ko"><meta charset="utf-8"><style>body{margin:0;font-family:system-ui;color:#172431;text-align:right}'
            '#label{font-size:12px;color:#718797}#value{font-size:30px;font-weight:750;font-variant-numeric:tabular-nums}#day{font-size:12px;color:#718797}</style>'
            '<div id="label">표시 시각</div><div id="value"></div><div id="day"></div><script>'+clock_javascript()+
            'const cfg='+json.dumps({k:cfg[k] for k in CLOCK_FIELDS if k in cfg})+';'
            "function paint(){const stamp=applicationClock(cfg).toISOString();document.getElementById('value').textContent=stamp.slice(11,19);document.getElementById('day').textContent=stamp.slice(0,10);}paint();setInterval(paint,250);</script></html>")


def render_clock_settings(cfg,save_settings,forecast=None):
    st.subheader('시간 진행 설정')
    options=['기간 선택 후 자동 진행','실제 현재 시각']
    mode=st.radio('시간 기준',options,index=0,key='forecast_clock_mode')
    if mode==options[0]:
        first=application_now(cfg).replace(microsecond=0)
        if cfg.get('clock_start'):first=datetime.fromisoformat(cfg['clock_start'])
        elif forecast is not None and len(forecast):
            first=datetime.fromisoformat(str(forecast['시각'].min()))
        last=datetime.fromisoformat(cfg['clock_end']) if cfg.get('clock_end') else first+timedelta(days=1)
        if forecast is not None and len(forecast) and not cfg.get('clock_end'):
            last=max(first+timedelta(minutes=1),datetime.fromisoformat(str(forecast['시각'].max())))
        a,b=st.columns(2)
        with a:
            sd=st.date_input('시작 날짜',value=first.date(),key='forecast_clock_start_day')
            stime=st.time_input('시작 시간',value=first.time(),step=timedelta(seconds=1),key='forecast_clock_start_time')
        with b:
            ed=st.date_input('종료 날짜',value=last.date(),key='forecast_clock_end_day')
            etime=st.time_input('종료 시간',value=last.time(),step=timedelta(seconds=1),key='forecast_clock_end_time')
        repeat=st.checkbox('기간 끝에서 처음부터 반복',value=bool(cfg.get('clock_repeat',False)),key='forecast_clock_repeat')
        if st.button('이 기간으로 시작',type='primary',key='forecast_clock_apply'):
            start=datetime.combine(sd,stime);end=datetime.combine(ed,etime)
            if end<=start:st.error('종료 시각을 시작 시각보다 뒤로 지정해 주세요.')
            else:
                cfg.update(clock_mode='period',clock_start=start.isoformat(),clock_end=end.isoformat(),clock_started_ms=int(time.time()*1000),clock_offset_s=0,clock_running=True,clock_repeat=repeat)
                save_settings(cfg);st.rerun()
    elif st.button('현재 시각으로 적용',key='forecast_clock_wall_apply'):
        cfg['clock_mode']='realtime';save_settings(cfg);st.rerun()
    if cfg.get('clock_mode')=='period':
        left,right=st.columns(2)
        if left.button('시간 일시정지',disabled=not cfg.get('clock_running',True),key='forecast_clock_pause'):
            cfg['clock_offset_s']=period_elapsed(cfg);cfg['clock_running']=False;save_settings(cfg);st.rerun()
        if right.button('시간 계속 진행',disabled=cfg.get('clock_running',True),key='forecast_clock_resume'):
            cfg['clock_started_ms']=int(time.time()*1000);cfg['clock_running']=True;save_settings(cfg);st.rerun()
        st.caption(cfg['clock_start'].replace('T',' ')+' ~ '+cfg['clock_end'].replace('T',' ')+' · '+('끝에서 반복' if cfg.get('clock_repeat') else '끝에서 정지'))
    st.iframe(clock_frame(cfg),height=90)
    st.caption('CCTV 재생과 독립적으로 진행합니다. 플랫폼 사이니지에서 최대 60배속까지 선택할 수 있습니다.')
