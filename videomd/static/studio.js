'use strict';
const $ = id => document.getElementById(id);
const doc = $('doc'), modal = $('modal'), content = $('content');
const headers = {'X-VideoMD':document.querySelector('meta[name=token]').content};
let project, info, current=0, frame=0, generation=0, previewId=0, timer, job, lastTrack;
const source = () => doc.value;
const notice = (msg,bad=false) => {
  $('notice').textContent=msg;
  $('notice').className=bad?'bad':'';
};
function report(error) {
  const msg=String(error.message || error);
  notice(msg,true);
  if(modal.open){
    $('dialogError')?.remove();
    const e=add('p',msg); e.id='dialogError'; e.className='bad';
  }
}
window.addEventListener('unhandledrejection',e=>report(e.reason));
async function api(route,data={}) {
  const res = await fetch('/'+route,{method:'POST',headers,body:JSON.stringify(data)});
  if(!res.ok)throw Error((await res.json()).error);
  return route==='preview'?URL.createObjectURL(await res.blob()):res.json();
}
function add(tag,label=''){
  const e=document.createElement(tag); e.textContent=label; content.append(e); return e;
}
function dialog(title){
  $('heading').textContent=title; content.replaceChildren();
  if(!modal.open)modal.showModal();
}
function action(label,fn,primary=false){
  const b=add('button',label);
  if(primary)b.className='primary';
  b.onclick=async()=>{b.disabled=true;try{await fn()}finally{b.disabled=false}};
}
function input(label,value,type='text'){
  const wrap=add('label',label),e=document.createElement('input');
  e.type=type;e.value=value;wrap.append(e);return e;
}
function download(name,data){
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([data]));a.download=name;a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),2000);
}
function stopMovie(){
  $('movie').pause(); $('movie').hidden=true; $('view').hidden=false; $('back').hidden=true;
}
function requireInfo(){
  if(!info)throw Error('请等待语法校验通过');
  return info;
}
function lines(){
  $('nums').textContent=source().split('\n').map((_,i)=>i+1).join('\n')+'\n';
  $('nums').scrollTop=doc.scrollTop;
}
doc.onscroll=()=>$('nums').scrollTop=doc.scrollTop;
function modified(){
  stopMovie(); lines(); info=null; generation++; previewId++;
  if(!job)notice('正在检查语法…');
  $('saveState').textContent=project.text===source()?'已保存':'● 未保存';
  clearTimeout(timer);timer=setTimeout(refresh,260);
}
function replace(text){
  modal.close();doc.value=text;modified();
  clearTimeout(timer);return refresh();
}
async function refresh(){
  const id=++generation, text=source();
  try{
    const data=await api('compile',{text});
    if(id!==generation)return;
    info=data;
    const {film,timeline}=data;
    const total=timeline.at(-1).start+timeline.at(-1).frames;
    $('seek').max=total-1;
    $('meta').textContent=film.aspect+' · '+film.fps+' FPS';
    $('stats').textContent=timeline.length+' 镜头 · '+(total/film.fps).toFixed(2)+' s';
    if(!job)notice('✓ 校验通过    /    '+film.title);
    if(lastTrack!==text){
      document.querySelectorAll('#track img').forEach(e=>URL.revokeObjectURL(e.src));
      $('track').replaceChildren();lastTrack=text;
      const cells=timeline.map((slot,i)=>{
        const b=document.createElement('button'),img=new Image(),label=document.createElement('span');
        b.style.flex=slot.frames+' 0 0px';
        label.textContent=String(i+1).padStart(2,'0')+'   '+film.shots[i].title+'   ·   '+film.shots[i].duration+'s';
        b.onclick=()=>{move(slot.start,true);focusShot(i)};
        b.append(img,label);$('track').append(b);return img;
      });
      (async()=>{
        for(let i=0;i<cells.length && text===lastTrack;i++){
          try{
            const url=await api('preview',{text,index:i,p:.55,small:true});
            if(cells[i].isConnected)cells[i].src=url;else URL.revokeObjectURL(url);
          }catch{cells[i].alt='素材不可用'}
        }
      })();
    }
    move(Math.min(frame,total-1));
  }catch(e){if(id===generation){lastTrack=null;info=null;report(e)}}
}
function focusShot(i){
  if(!info)return;
  focusLine(info.lines[i]);
}
function focusLine(line){
  const n=line-1;
  const start=n?source().split('\n').slice(0,n).join('\n').length+1:0;
  doc.focus();doc.setSelectionRange(start,start);
  doc.scrollTop=Math.max(0,n*parseFloat(getComputedStyle(doc).lineHeight)-24);
}
async function move(n,jump=false){
  if(!info)return;
  stopMovie();frame=n;
  const idx=info.timeline.findIndex(s=>s.start+s.frames>n);
  if(idx<0)return;
  current=idx;
  const slot=info.timeline[idx],fps=info.film.fps;
  $('seek').value=n;
  $('shot').textContent=(idx+1)+' / '+info.film.shots[idx].title;
  $('time').textContent=(n/fps).toFixed(2)+' / '+((Number($('seek').max)+1)/fps).toFixed(2)+'s';
  [...$('track').children].forEach((b,i)=>b.classList.toggle('active',i===idx));
  if(jump)$('track').children[idx]?.scrollIntoView({block:'nearest',inline:'nearest'});
  const id=++previewId;
  let url;
  try{
    url=await api('preview',{text:source(),index:idx,p:(n-slot.start)/(slot.frames-1)});
  }catch(e){
    if(id===previewId)report(e);
    return;
  }
  if(id!==previewId){URL.revokeObjectURL(url);return}
  URL.revokeObjectURL($('view').src);$('view').src=url;
}
doc.oninput=modified;
doc.onclick=()=>{
  if(!info)return;
  const pos=source().slice(0,doc.selectionStart).split('\n').length;
  const i=info.lines.filter(l=>l<=pos).length-1;
  if(i>=0 && i!==current)move(info.timeline[i].start,true);
};
let scrub;
$('seek').oninput=()=>{clearTimeout(scrub);scrub=setTimeout(()=>move(+$('seek').value),50)};
$('back').onclick=stopMovie;
$('save').onclick=async()=>{
  const text=source();
  const {base}=await api('save',{text,base:project.base});
  project.text=text;project.base=base;
  $('saveState').textContent=text===source()?'已保存':'● 未保存';
  notice('已保存 · '+base.slice(0,10));
};
document.addEventListener('keydown',e=>{
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();$('save').click()}
});
window.onbeforeunload=e=>{if(project&&source()!==project.text){e.preventDefault();e.returnValue=true}};
$('download').onclick=()=>download(project.name,source());
$('spec').onclick=e=>{e.preventDefault();download('film.json',JSON.stringify(requireInfo().film,null,2))};
function review(proposal,before){
  dialog('检查变更');
  add('pre',proposal.diff || (proposal.edit?'没有源文件变化':proposal.text));
  if(proposal.impact){
    const {rerender,reusable,audio_changed}=proposal.impact;
    add('p','预计重新绘制：'+(rerender.join('、')||'无')+
      '。已有缓存时可复用：'+(reusable.join('、')||'无')+'。分辨率和素材不变时适用。');
    if(audio_changed.length)add('p','配音轨变更：'+audio_changed.join('、')+'。导出仍会重新混音。');
    if(rerender.length){
      const indices=new Map(requireInfo().film.shots.map((s,i)=>[s.id,i]));
      const select=add('select');
      select.setAttribute('aria-label','对比镜头');
      for(const id of rerender)select.add(new Option(id,id));
      const pair=add('div');pair.className='preview-pair';
      action('对比镜头中间帧',async()=>{
        if(source()!==before)throw Error('草稿已变化，请重新生成');
        const index=indices.get(select.value);
        pair.replaceChildren();
        await Promise.all([[before,'修改前'],[proposal.text,'修改后']].map(async ([text,label])=>{
          const panel=document.createElement('div');
          const title=document.createElement('p');title.textContent=label;panel.append(title);pair.append(panel);
          try{
            const url=await api('preview',{text,index,p:.5,small:true});
            if(!panel.isConnected){URL.revokeObjectURL(url);return}
            const img=new Image();img.alt=label;
            img.onload=img.onerror=()=>URL.revokeObjectURL(url);
            img.src=url;panel.append(img);
          }catch(e){
            const message=document.createElement('p');message.className='bad';message.textContent=e.message;
            panel.append(message);
          }
        }));
      });
    }
  }
  action('应用到草稿',()=>{
    if(source()!==before)throw Error('草稿已变化，请重新生成');
    return replace(proposal.text);
  },true);
}
$('open').onclick=()=>{
  dialog('载入源文件');
  add('p','载入会替换编辑区草稿。保存仍写入 '+project.name+'，原内容可在历史中找到。');
  action('选择本地 Markdown',()=>$('picker').click());
  for(const [key,label] of [['ride','动画 · 上学路上的彩虹'],['code','技术讲解 · 把视频写进 Git']]){
    action(label,async()=>review({text:await (await fetch('/'+key+'.video.md')).text()},source()));
  }
};
$('picker').onchange=async e=>{
  const file=e.target.files[0]; if(file)review({text:await file.text()},source());e.target.value='';
};
$('history').onclick=async()=>{
  dialog('历史版本');
  const history=await api('history');
  if(!history.length)add('p','第一次保存修改后，这里会保留修改前的源文件。');
  for(const row of history)action(new Date(row.date*1000).toLocaleString()+'  ·  '+row.base.slice(0,10),async()=>{
    const text=source();review(await api('restore',{base:row.base,text}),text);
  });
};
$('insert').onclick=async()=>{
  const id='shot'+Date.now().toString().slice(-7);
  await replace(source().trimEnd()+'\n\n## 新镜头 {#'+id+'}\n@duration 3s\n\n> 在这里写旁白。\n');
  if(info){const i=info.timeline.length-1;focusShot(i);move(info.timeline[i].start,true)}
};
async function change(fields,reviewFirst=false){
  const data=requireInfo(),text=source(),id=data.film.shots[current].id;
  const changes=Object.entries(fields).map(([field,value])=>({id,field,value}));
  const proposal=await api('patch',{text,edit:{base:data.revision,changes}});
  if(source()!==text)throw Error('草稿已变化');
  if(reviewFirst)review(proposal,text);else await replace(proposal.text);
}
$('editShot').onclick=()=>{
  const s=requireInfo().film.shots[current];
  dialog('编辑镜头 · '+s.id);
  const title=input('镜头名',s.title),duration=input('时长（秒）',s.duration,'number');
  duration.step='.1';duration.min='.5';duration.max='120';
  const caption=input('旁白字幕',s.caption);
  action('查看变更',()=>change({title:title.value,duration:Number(duration.value),caption:caption.value},true),true);
};
$('asset').onclick=()=>{requireInfo();$('media').click()};
$('media').onchange=async e=>{
  const file=e.target.files[0]; if(!file)return;
  e.target.value='';
  const before=source(),idx=current;
  const res=await fetch('/upload',{method:'POST',headers:{...headers,'X-Name':encodeURIComponent(file.name)},body:file});
  const data=await res.json();
  if(!res.ok)throw Error(data.error);
  if(before!==source()||idx!==current)throw Error('当前镜头已变更，素材已保存到 '+data.path);
  const visual=/\.(mov|webm|mp4)$/.test(data.path)?'video':'image';
  await change(/\.(mp3|wav|aac|m4a|flac)$/.test(data.path)?{audio:data.path,voice:null}:{visual,source:data.path},true);
};
$('draft').onclick=()=>{
  dialog('从文字开始');
  const area=add('textarea');area.rows=8;area.placeholder='粘贴一段原文，每段会生成一个或多个镜头。';
  for(const ai of project.ai?[false,true]:[false]){
    action(ai?'发送到已配置的模型生成分镜':'本地分段生成',async()=>{
      const before=source();review(await api('draft',{text:area.value,ai}),before);
    },!ai);
  }
};
$('agent').onclick=()=>{
  const s=requireInfo().film.shots[current];
  dialog('AI 修改 · '+s.id);
  add('p','联网功能会发送工程文本或镜头描述，可能产生费用。先看差异，再应用修改。');
  if(!project.ai&&!project.image){
    add('pre','配置环境变量后重启工作台\nVIDEOMD_BASE_URL\nVIDEOMD_MODEL 或 VIDEOMD_IMAGE_MODEL\nVIDEOMD_API_KEY（按需）');
    action('复制 Agent 任务',async()=>{
      await navigator.clipboard.writeText('请先调用 video_compile，按镜头 ID '+s.id+' 生成 video_patch 修改并展示 diff。\n'+source());
      modal.close();notice('已复制任务和源文件');
    });return;
  }
  const area=add('textarea');area.rows=4;area.placeholder='例如，把 '+s.id+' 的时长改成 6 秒，旁白再短一点。';
  for(const route of ['ai','image']){
    if(!project[route])continue;
    action(route==='ai'?'发送修改指令':'为当前镜头生成图片',async()=>{
      const text=source();review(await api(route,{text,instruction:area.value,id:s.id}),text);
    },true);
  }
};
$('help').onclick=()=>{
  dialog('Video Markdown 3.1');
  add('pre','# 片名\n@aspect 16:9\n@fps 24\n@music dawn\n\n## 标题 {#hello}\n@duration 4s\n@visual title\n\n一行副标题\n\n> 字幕和旁白');
  add('p','画面可选 title、ride、code、bars、flow、image、video。图表每行写名称和数值，流程图每行写一个节点。素材可用“导入素材”添加。');
  add('p','配音使用 @audio assets/voice.wav 或 @voice zh-CN-XiaoyiNeural。在线语音需在导出时授权。');
  add('p','点击时间线定位源文件。拖动进度条预览单帧。试播会生成 360p 视频。');
};
function busy(value){
  $('progress').hidden=$('cancel').hidden=!value;
  $('export').disabled=$('play').disabled=value;
}
async function render(height,tts){
  requireInfo();modal.close();
  const text=source();
  busy(true);$('progress').value=0;
  try{
    let state=await api('render',{text,height,tts});job=state.id;
    while(state.running){
      notice(state.message);$('progress').value=state.progress;
      await new Promise(r=>setTimeout(r,400));
      state=await api('status');
      if(state.id!==job)throw Error('任务已切换');
    }
    if(state.error)throw Error(state.error);
    const path='/exports/'+job;
    $('links').replaceChildren();
    for(const suffix of ['mp4','srt','render.json']){
      const a=document.createElement('a');
      a.textContent='↓ '+suffix.toUpperCase();a.href=path+'.'+suffix;a.download='film.'+suffix;
      $('links').append(a);
    }
    notice(height+'p · '+state.report.frames+' 帧 · 复用 '+state.report.reused.length+' 个镜头'+(source()===text?'':' · 旧草稿'));
    if(text===source()){
      $('view').hidden=true;$('movie').hidden=false;$('back').hidden=false;
      $('movie').src=path+'.mp4';$('movie').play().catch(()=>{});
    }
  }finally{job=null;busy(false)}
}
$('play').onclick=()=>render(360,false);
$('cancel').onclick=()=>api('cancel',{id:job});
$('export').onclick=()=>{
  const film=requireInfo().film;
  dialog('导出视频');
  const select=add('select');
  for(const h of [720,1080,480,360])select.add(new Option(h+'p · '+film.aspect,h));
  add('p','按编辑区当前版本生成 MP4、SRT 和渲染报告。输出保存在工程的 exports 目录。');
  const tts=film.shots.some(s=>s.voice)?input('允许发送旁白到 Edge TTS','','checkbox'):null;
  if(tts)add('p','预检不联网；在线配音的实际长度会在导出时核对。');
  const checks=add('div');
  action('检查并导出',async()=>{
    const text=source(),height=Number(select.value),allow=Boolean(tts?.checked);
    checks.textContent='正在检查字幕和本地素材…';
    const result=await api('check',{text,height,tts:allow});
    if(!modal.open||!checks.isConnected)return;
    if(text!==source()||height!==Number(select.value)||allow!==Boolean(tts?.checked)){
      checks.textContent='设置已变化，请重新检查。';return;
    }
    checks.replaceChildren();
    for(const issue of result.issues){
      const p=document.createElement('p');
      p.className=issue.severity==='error'?'bad':'';
      p.textContent=(issue.line?'第 '+issue.line+' 行 · ':'')+(issue.shot?'#'+issue.shot+' · ':'')+issue.message;
      if(issue.line){
        const button=document.createElement('button');button.textContent='定位';
        button.onclick=()=>{modal.close();focusLine(issue.line)};p.append(' ',button);
      }
      checks.append(p);
    }
    if(result.valid)await render(height,allow);
  },true);
};
(async()=>{
  project=await api('load');$('name').textContent=project.name;await replace(project.text);
})();
