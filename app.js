'use strict';
const $ = id => document.getElementById(id);
const icons = {
  pulse: 'M2 12h5l4-9 4 18 3-9h4',
  history: 'M3 10a9 9 0 1 1 2 8M3 4v6h6M12 7v5l3 2',
  link: 'M10 14a5 5 0 0 0 7 0l4-4a5 5 0 0 0-7-7l-2 2M14 10a5 5 0 0 0-7 0l-4 4a5 5 0 0 0 7 7l2-2',
  sliders:'M3 7h3m5 0h10M3 17h10m5 0h3M11 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M18 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0',
  book:'M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14',
  download:'M12 3v12m-5-5 5 5 5-5M4 15v4q0 2 2 2h12q2 0 2-2v-4',
  play:'M6 4v16l13-8z', stop:'M5 5h14v14H5z',
  clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2'
};
const icon = name => `<svg width="17" height="17" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none" aria-hidden="true"><path d="${icons[name]}"/></svg>`;
document.querySelectorAll('[data-icon]').forEach(el => el.innerHTML=icon(el.dataset.icon));
const number = n => n==null?'—':n.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2});
const money = n => n==null?'—':(n<0?'−':'')+'₹'+number(Math.abs(n));
const tone = n => n>0?'pos':n<0?'neg':'';
const time = t => String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0');
const dateText = s => new Date(s+'T00:00:00').toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric'});
const text = (id,value) => $(id).textContent=value;
let state,preview,simulation,liveDraft,playing=false,journal=false,dates=[],chart,toastTimer,busy=false,offline=false,revision=0;
let exportRows=[];
for(let t=930;t>=570;t-=5)$('eod').add(new Option(time(t),time(t)));
const presets = {
  base:['Down','First',60,40,false], a:['Down','First',60,25,true],
  b:['Both','Morning',60,60,true], c:['Down','First',100,40,false],
  d:['Down','First',120,40,false], e:['Down','First',150,40,false]
};
function settings(){
  return {direction:$('direction').querySelector('.active').textContent,rule:$('rule').value,
    target:+$('target').value||($('hold').checked?60:0),stop:+$('stop').value,
    hold:$('hold').checked,units:+$('units').value,fee:+$('fee').value,
    eod:$('eod').value,limit:$('rule').value==='Every'?+$('limit').value:1};
}
function setDirection(side){
  for(const b of $('direction').children){
    b.classList.toggle('active',b.textContent===side);
    b.setAttribute('aria-pressed',b.textContent===side);
  }
}
function updateForm(){
  const c=settings();
  $('target').disabled=c.hold;
  $('cap').hidden=$('limit').disabled=c.rule!=='Every';
  text('risk',money(c.stop*c.units+c.fee));
  $('preset').value=Object.keys(presets).find(key=>{
    const [side,rule,target,stop,hold]=presets[key];
    return c.direction===side && c.rule===rule && (hold||c.target===target) && c.stop===stop && c.hold===hold;
  })||'custom';
}
function fill(c){
  for(const key of ['rule','target','stop','units','fee','eod','limit'])$(key).value=c[key];
  $('hold').checked=c.hold;
  setDirection(c.direction);
  updateForm();
}
$('direction').onclick=e=>{if(e.target.tagName==='BUTTON'){setDirection(e.target.textContent);updateForm()}};
$('fields').oninput=e=>{
  if(e.target.id==='preset'){
    const preset=presets[e.target.value];
    if(!preset)return;
    const [direction,rule,target,stop,hold]=preset;
    fill({...settings(),direction,rule,target,stop,hold});
  }else updateForm();
};
$('reset').onclick=()=>fill({direction:'Down',rule:'First',target:60,stop:40,hold:false,units:65,fee:60,eod:'15:25',limit:1});
function notify(msg){
  clearTimeout(toastTimer);
  text('toast',msg);
  $('toast').hidden=false;
  toastTimer=setTimeout(()=>$('toast').hidden=true,4500);
}
async function api(path,data){
  const response=await fetch('/'+path,data===undefined?{}:{
    method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)
  });
  const reply=await response.json();
  if(!response.ok)throw Error(reply.error||'Request failed.');
  return reply;
}
async function login(){
  $('url').value='';
  text('feedback','Open the link to start a new daily session.');
  $('openLogin').hidden=true;
  $('auth').showModal();
  try{
    const r=await api('auth',{});
    $('openLogin').href=r.url;
    $('openLogin').hidden=false;
  }catch(err){text('feedback',err.message)}
}
$('login').onclick=login;
$('help').onclick=()=>$('guide').showModal();
document.querySelectorAll('.x').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('auth').onclose=()=>{$('url').value='';$('openLogin').removeAttribute('href')};
$('url').oninput=()=>text('feedback',$('url').value.includes('auth_code=')?'Redirect received. Click Connect.':'Paste the complete redirect address.');
$('paste').onclick=async()=>{
  try{$('url').value=await navigator.clipboard.readText();$('url').oninput()}
  catch{ $('url').focus();text('feedback','Press Ctrl+V in the redirect field.'); }
};
$('connect').onclick=async()=>{
  $('connect').disabled=true;
  text('feedback','Checking login…');
  try{
    await api('login',{url:$('url').value});
    $('auth').close();
    notify('FYERS connected. Loading NIFTY contract…');
    await refresh();
  }catch(e){text('feedback',e.message)}
  finally{$('connect').disabled=false}
};
$('url').onkeydown=e=>{if(e.key==='Enter')$('connect').click()};
async function getDates(){
  dates=await api('dates');
  const current=$('day').value;
  $('day').replaceChildren(...dates.map(d=>new Option(dateText(d),d)));
  if(dates.includes(current))$('day').value=current;
}
async function runReplay(){
  if(!$('form').reportValidity())return;
  const id=++revision;
  try{
    const result=await api('replay',{date:$('day').value,config:settings()});
    if(id===revision && playing){simulation=result;render()}
  }catch(e){notify(e.message)}
}
$('day').onchange=runReplay;
$('replay').onclick=async()=>{
  if(playing||!state)return;
  try{
    await getDates();
    if(!dates.length)return notify('No complete FYERS sessions available yet.');
    liveDraft=settings();
    playing=true;journal=false;
    await runReplay();
    if(!simulation){playing=false;render()}
  }catch(e){notify(e.message)}
};
$('live').onclick=()=>{
  if(!playing)return;
  revision++;playing=false;simulation=null;
  fill(liveDraft);render();
};
$('save').onclick=async()=>{
  if(!$('form').reportValidity())return;
  try{await api('save',settings());notify('Settings saved for your next start.')}
  catch(e){notify(e.message)}
};
$('form').onsubmit=async e=>{
  e.preventDefault();
  if(busy||!state)return;
  if(playing)return runReplay();
  if(!state.connected&&!state.running)return login();
  const open=state.day?.trades.some(t=>t.exit===null);
  if(state.running&&open&&!confirm('Close the paper position at the latest quote and stop for today?'))return;
  busy=true;$('start').disabled=true;
  try{
    state=await api(state.running?'stop':'start',settings());
    if(state.running)fill(state.config);
  }catch(e){notify(e.message)}
  finally{busy=false;render()}
};
$('today').onclick=()=>{journal=false;render()};
$('journal').onclick=()=>{journal=true;render()};
function render(){
  if(!state||playing&&!simulation)return;
  const s=playing?simulation:state;
  const bars=s.bars,day=s.day,trades=day?.trades||[],open=trades.find(t=>t.exit===null);
  const bar=bars.at(-1),price=s.ltp??bar?.close;
  const running=!playing&&state.running;
  const done=day&&!day.active;
  const closed=state.time>='15:30:00';
  const locked=!playing&&(running||!!open||!!(trades.length&&!done));
  $('fields').disabled=locked;
  $('reset').disabled=locked;
  $('live').classList.toggle('active',!playing);
  $('replay').classList.toggle('active',playing);
  $('login').classList.toggle('ok',state.connected);
  $('login').lastElementChild.textContent=state.connected?'FYERS connected':'Connect FYERS';
  text('clock',state.time+' IST');
  text('mode',playing?'Replay':'Paper only');
  $('mode').classList.toggle('play',playing);
  text('subtitle',dateText(s.date)+' · 5 min · '+(s.symbol||'NIFTY near month'));
  $('day').hidden=!playing;
  const warning=offline?'Lost connection to the local bot. Check its terminal.':state.error||
    (playing&&state.running?'Live paper monitoring is running in the background.':!playing&&state.stale&&!closed?'Quote delayed. Waiting for a fresh price.':'');
  $('error').hidden=!warning;text('error',warning);
  let title='Ready to start',msg='Set parameters, then start monitoring today’s session.';
  if(playing){title='Replay complete';msg=day.message}
  else if(!state.connected){title='Connect FYERS';msg='Sign in for today’s market data, then start the bot.'}
  else if(!state.symbol){title='Connecting';msg='Finding the active NIFTY futures contract.'}
  else if(done){title='Session complete';msg=day.message}
  else if(open&&!running){title='Open position · Resume required';msg='Resume to reconcile missed candles and monitor this position.'}
  else if(running){
    title=open?'Position open':state.time<'09:15:00'?'Armed for 09:15':'Monitoring';
    msg=state.time<'09:15:00'?'Monitoring starts at the opening bell.':state.gap||day.message;
  }else if(closed){title='Market closed';msg='Save your next setup or replay a completed session.'}
  else if(day){title='Bot stopped';msg=day.message}
  text('state',title);text('message',msg);
  $('stateIcon').innerHTML=icon(playing?'history':running?'pulse':!state.connected?'link':'clock');
  $('stateIcon').classList.toggle('on',playing||running);
  text('feed',playing?'Historical bars':state.received?'Quote received '+state.received:closed?'After hours':'IST · 09:15–15:30');
  const action=playing?'Run replay':running?(open?'Close position & stop':'Stop bot'):!state.connected?'Connect FYERS':open?'Resume bot':'Start bot';
  $('start').innerHTML=icon(running?'stop':!state.connected&&!playing?'link':'play')+action;
  $('start').classList.toggle('stop',running);
  $('start').disabled=busy||offline||(!playing&&!running&&state.connected&&(!state.symbol||(!open&&(closed||!!(trades.length&&done)))));
  $('save').hidden=playing||locked;
  text('price',number(price));
  text('priceNote',s.ltp!=null?'FYERS quote':bar?'Last candle close':'Waiting for feed');
  text('vwap',number(bar?.vwap));
  text('gap',bar?.vwap!=null?number(price-bar.vwap)+' pts vs VWAP':'5-minute candles');
  text('position',open?(open.sign===1?'Long':'Short'):'Flat');
  $('position').className=open?tone(open.sign):'';
  text('count',open?open.units+' units at '+number(open.entry):trades.length+' session trade'+(trades.length===1?'':'s'));
  const total=trades.reduce((n,t)=>n+(t.net??s.current?.net??0),0);
  const pnl=open&&!s.current?null:total;
  text('pnl',money(pnl));$('pnl').className=tone(pnl);
  text('cost',open?'Includes open P&L':money(trades.reduce((n,t)=>n+t.fee,0))+' costs');
  const example=!playing&&!bars.length&&preview;
  text('chartTitle',example?'Previous session preview':'Intraday price');
  text('chartNote',example?dateText(preview.date)+' · Recorded FYERS prices':bars.length?bars.length+' closed candles · '+time(bar.t+5)+' IST':'Closed five-minute candles');
  chart=example?preview:s;
  draw();
  const first=day?.first;
  text('signal',first?'First cross  ·  '+first.side+' at '+first.time+' IST  ·  Close '+number(first.price)+'  ·  VWAP '+number(first.vwap):
    playing?'No cross before square-off.':running?'Waiting for the first VWAP cross.':'Signals use completed candles from 09:15 IST.');
  $('journal').hidden=playing;
  $('today').classList.toggle('active',!journal);
  $('journal').classList.toggle('active',journal);
  text('today',playing?'Replay trades':'Session trades');
  renderTrades(journal?state.archive:trades.map(t=>({...t,date:day.date,symbol:day.symbol})),s.current);
}
function renderTrades(trades,current){
  const headers=['Side','Entry IST','Entry','Target','Stop','Exit IST','Exit','Reason','Net P&L'];
  if(journal)headers.unshift('Date');
  exportRows=[['Date','Symbol','Side','Entry IST','Entry price','VWAP','Units','Target','Stop','Exit IST','Exit price','Reason','Points','Cost INR','Net INR']];
  const rows=trades.map(t=>{
    const net=t.net??current?.net;
    const side=t.sign===1?'Long':'Short';
    exportRows.push([t.date,t.symbol,side,t.entered,t.entry,t.vwap,t.units,t.target,t.stop,t.exited,t.exit,t.reason,t.points??current?.points,t.fee,net]);
    const cells=[side+' × '+t.units,t.entered,number(t.entry),t.target==null?'EOD':number(t.target),number(t.stop),t.exited||'—',number(t.exit),t.reason,money(net)];
    if(journal)cells.unshift(t.date);
    return '<tr>'+cells.map((v,i)=>'<td class="'+(i===cells.length-1?tone(net):i===Number(journal)?tone(t.sign):'')+'">'+v+'</td>').join('')+'</tr>';
  });
  $('export').disabled=!trades.length;
  const html=rows.length?'<table><thead><tr>'+headers.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.join('')+'</tbody></table>':
    '<div class="empty">'+(journal?'Your saved paper trades will appear here.':playing?'No trades met these rules.':'Entry, target, stop and exit details will appear here.')+'</div>';
  if($('table').innerHTML!==html)$('table').innerHTML=html;
}
$('export').onclick=()=>{
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([exportRows.map(row=>row.join(',')).join('\r\n')],{type:'text/csv'}));
  link.download='NIFTY-'+(playing?'replay':journal?'journal':'paper')+'-'+exportRows[1][0]+'.csv';
  link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
let lastDrawing='';
function draw(){
  if(!chart)return;
  const plot=$('plot'),bars=chart.bars,W=plot.clientWidth,H=plot.clientHeight;
  const key=JSON.stringify([chart.date,bars,chart.day?.trades,W,H,playing]);
  if(key===lastDrawing)return;
  lastDrawing=key;
  plot.onpointermove=plot.onpointerleave=null;
  if(!bars.length){plot.textContent='Waiting for completed FYERS candles.';return}
  const left=60,right=W-12,top=12,bottom=H-28;
  const prices=bars.flatMap(b=>[b.close,b.vwap]).filter(n=>n!=null);
  const lo=Math.min(...prices),hi=Math.max(...prices);
  const step=Math.max(1,Math.ceil((hi-lo)/20)*5);
  const min=Math.floor(lo/step)*step,max=Math.max(min+step,Math.ceil(hi/step)*step);
  const x=i=>left+i*(right-left)/Math.max(1,bars.length-1);
  const y=n=>top+(max-n)*(bottom-top)/(max-min);
  const path=field=>bars.map((b,i)=>b[field]==null?'':(i&&bars[i-1][field]!=null?'L':'M')+x(i).toFixed(1)+' '+y(b[field]).toFixed(1)).join('');
  let grid='',dots='';
  for(let n=min;n<=max;n+=step){
    grid+='<path d="M'+left+' '+y(n)+'H'+right+'" stroke="#e1e7ef" stroke-dasharray="3 4"/><text x="'+(left-9)+'" y="'+(y(n)+4)+'" text-anchor="end">'+n.toLocaleString('en-IN')+'</text>';
  }
  const stride=Math.max(1,Math.ceil((bars.length-1)/Math.max(1,Math.floor((right-left)/74))));
  bars.forEach((b,i)=>{
    if(i%stride===0)grid+='<text x="'+Math.min(x(i),right-9)+'" y="'+(H-6)+'" text-anchor="middle">'+time(b.t+5)+'</text>';
  });
  if(chart===simulation||chart===state){
    for(const trade of chart.day?.trades||[]){
      for(const [at,fill,color] of [[trade.entered,trade.entry,'#1a69cf'],[trade.exited,trade.exit,'#b93555']]){
        if(!at)continue;
        const i=bars.findIndex(b=>time(b.t+5)===at.slice(0,5));
        if(i>=0&&fill>=min&&fill<=max)dots+='<circle cx="'+x(i)+'" cy="'+y(fill)+'" r="5" fill="'+color+'" stroke="white" stroke-width="2"><title>'+at+' · '+number(fill)+'</title></circle>';
      }
    }
  }
  plot.innerHTML=`<svg viewBox="0 0 ${W} ${H}" fill="none" role="img" aria-label="NIFTY futures closes and intraday VWAP">
  <defs><linearGradient id="fade" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#1aad90" stop-opacity=".18"/><stop offset="1" stop-color="#1aad90" stop-opacity=".01"/></linearGradient></defs>
  <g fill="#728195" font-size="11">${grid}</g>
  <path d="${path('close')}L${x(bars.length-1)} ${bottom}H${left}Z" fill="url(#fade)"/>
  <path d="${path('close')}" stroke="#008870" stroke-width="2.2" stroke-linejoin="round"/>
  <path d="${path('vwap')}" stroke="#df8b21" stroke-width="2" stroke-linejoin="round"/>
  <circle cx="${x(bars.length-1)}" cy="${y(bars.at(-1).close)}" r="3.5" fill="#008870"/>${dots}
  <path id="marker" visibility="hidden" d="M0 ${top}V${bottom}" stroke="#738296" stroke-dasharray="3 4"/></svg><div hidden id="tip"></div>`;
  plot.onpointermove=e=>{
    const i=Math.min(bars.length-1,Math.max(0,Math.round((e.clientX-plot.getBoundingClientRect().left-left)/(right-left)*(bars.length-1))));
    const b=bars[i];
    $('marker').setAttribute('visibility','visible');
    $('marker').setAttribute('transform','translate('+x(i)+',0)');
    $('tip').hidden=false;
    $('tip').innerHTML=time(b.t+5)+' IST<br>Close '+number(b.close)+'<br>VWAP '+number(b.vwap);
    $('tip').style.left=(x(i)>W/2?x(i)-$('tip').offsetWidth-9:x(i)+9)+'px';
  };
  plot.onpointerleave=()=>{$('tip').hidden=true;$('marker').setAttribute('visibility','hidden')};
}
new ResizeObserver(draw).observe($('plot'));
async function refresh(){
  if(busy)return;
  try{
    const fresh=await api('state');
    if(busy)return;
    const init=state?.date!==fresh.date;
    state=fresh;offline=false;
    if(init){
      fill(state.config);
      await getDates();
      if(dates.length&&!state.bars.length)preview=await api('replay',{date:dates[0],config:state.config});
    }
    render();
  }catch(e){
    offline=true;
    $('error').hidden=false;
    text('error','Cannot reach the bot. Check the local terminal and reopen the dashboard.');
    $('start').disabled=true;
  }
}
refresh();
setInterval(refresh,2000);
