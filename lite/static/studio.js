"use strict";
const Studio = (() => {
  const el = id => document.getElementById(id);
  const val = id => el(id).value;
  const call = (method,body) => api("api/studio/"+method,body);
  const guard = fn => async (...args) => {try {await fn(...args);} catch(e){toast(e.message,true);}};
  const key = "h3-lite-draft-v1";
  const media = (j,k) => "api/jobs/media?id="+encodeURIComponent(j.id)+"&kind="+(k || (j.image?"image":j.full_video?"full_video":"video"));
  let ready=false, last="", lastCloud="", changed=0, writing=false, tuned="", misses=0, current=null, browsing=[], shown=[], selected=new Set(), lastGrid="";
  let workType="", selecting=false, lastQueue="", lastFailed="", workKind="";
  let paintId=null, strokes=[], activePen=null;
  function drawMask() {
    const c=el("paintCanvas"), ctx=c.getContext("2d");
    ctx.clearRect(0,0,c.width,c.height);
    ctx.lineCap=ctx.lineJoin="round";
    ctx.strokeStyle=ctx.fillStyle="#ff3875";
    for(const line of strokes) {
      ctx.lineWidth=Math.min(c.width,c.height)*line[0]/100;
      ctx.beginPath();
      ctx.arc(line[1]*c.width,line[2]*c.height,ctx.lineWidth/2,0,2*Math.PI);
      ctx.fill();
      ctx.beginPath();
      ctx.moveTo(line[1]*c.width,line[2]*c.height);
      for(let i=3;i<line.length;i+=2)ctx.lineTo(line[i]*c.width,line[i+1]*c.height);
      ctx.stroke();
    }
    ctx.globalCompositeOperation="destination-in";
    ctx.fillStyle="rgba(0,0,0,.52)";
    ctx.fillRect(0,0,c.width,c.height);
    ctx.globalCompositeOperation="source-over";
  }
  function paintSetup(item, mask) {
    paintId=item?.id??null;
    activePen=null;
    strokes=mask && mask.id===paintId?structuredClone(mask.lines):[];
    el("paintOn").checked=!!strokes.length;
    el("paintTools").hidden=!strokes.length;
    el("paintBox").hidden=!item;
    if(!item)return;
    const c=el("paintCanvas"), scale=1024/Math.max(item.width,item.height);
    c.width=Math.max(1,Math.round(item.width*scale));
    c.height=Math.max(1,Math.round(item.height*scale));
    c.style.backgroundImage='url("library/'+encodeURIComponent(item.file)+'")';
    drawMask();
  }
  function paintBind() {
    const c=el("paintCanvas");
    el("paintOn").onchange=()=>{el("paintTools").hidden=!el("paintOn").checked;};
    el("undoPaint").onclick=()=>{strokes.pop();drawMask();};
    el("clearPaint").onclick=()=>{strokes=[];drawMask();};
    const point=e=>{
      const r=c.getBoundingClientRect(), norm=x=>Math.round(Math.min(1,Math.max(0,x))*10000)/10000;
      return [norm((e.clientX-r.left)/r.width),norm((e.clientY-r.top)/r.height)];
    };
    c.onpointerdown=e=>{
      if(activePen!==null || e.button!==0)return;
      if(strokes.length>=256 || strokes.reduce((s,l)=>s+l.length,0)>15997)return toast("笔画已满，请撤销或清空",true);
      c.setPointerCapture(e.pointerId);activePen=e.pointerId;
      strokes.push([+val("brushSize"),...point(e)]);drawMask();
    };
    c.onpointermove=e=>{
      if(e.pointerId!==activePen || !strokes.length)return;
      if(strokes.reduce((s,l)=>s+l.length,0)>15998){activePen=null;return toast("笔画已满",true);}
      const line=strokes.at(-1), [x,y]=point(e);
      if(Math.hypot(x-line.at(-2),y-line.at(-1))<.002)return;
      line.push(x,y);drawMask();
    };
    c.onlostpointercapture=c.onpointercancel=c.onpointerup=e=>{if(e.pointerId===activePen)activePen=null;};
  }
  const params=new Map();
  function tune(reset=false, a=null) {
    const edit=state.tray.some(t=>assetById(t.id)?.kind==="image");
    const first=assetById(state.tray[0]?.id);
    const item=first?.kind==="image"?first:null;
    if(reset || (item?.id??null)!==paintId)paintSetup(item,a?.mask);
    const available=!!state.config?.config?.image?.sft_ready;
    el("baseBox").hidden=!edit;
    el("sftHint").hidden=available;
    for(const o of el("editBase").options)o.disabled=["pair","sft"].includes(o.value)&&!available;
    const tag=String(edit);
    if (!reset && tuned===tag) return;
    if (!reset && tuned) params.set(tuned,advanced());
    if (!reset) a=params.get(tag);
    if (edit && tuned!==tag) el("useRewrite").checked=false;
    tuned=tag;
    el("editBase").value=edit?(a?.base??"qwen"):"dirty";
    const qwen=edit && val("editBase")==="qwen";
    el("refine").value=a?.refine??.15;
    el("strengthBox").hidden=!edit||qwen;
    el("denoiseBox").hidden=!edit;
    el("denoise").value=String(a?.denoise ?? 1);
    el("hiresBox").hidden=edit;
    const preset=val("preset");
    el("aSteps").value=a?.steps ?? (preset==="quick"?16:preset==="fine"?40:edit&&!qwen?30:25);
    el("aCfg").value=a?.cfg ?? (qwen?1:edit?4:2);
    el("strength").value=a?.strength ?? 1;
    el("sampler").value=a?.sampler ?? (edit?"euler":"er_sde");
    el("scheduler").value=a?.scheduler ?? (edit&&!qwen?"normal":"simple");
    el("negative").value=a?.negative ?? (qwen?"":"worst quality, bad anatomy, watermark, jpeg artifact, extra fingers, bad hands, fused limbs");
    el("hires").checked=a?.hires ?? (preset==="fine" || (preset!=="quick" && state.imageSize!=="1K"));
    el("refineBox").hidden=!el("hires").checked;
  }
  function advanced() {
    return {dualEngine:true,base:val("editBase"),refine:+val("refine"),mask:paintId&&el("paintOn").checked?{id:paintId,lines:strokes}:null,
      steps:+val("aSteps"),cfg:+val("aCfg"),strength:+val("strength"),negative:val("negative"),
      denoise:+val("denoise"),sampler:val("sampler"),scheduler:val("scheduler"),hires:el("hires").checked};
  }
  function pane(name) {
    if(name==="works") return gallery();
    if(name==="settings") return el("openSettings").click();
    document.body.dataset.pane=name;
    document.querySelectorAll("#dock button").forEach(b=>b.classList.toggle("on",b.dataset.pane===name));
    if(matchMedia("(max-width: 760px)").matches) window.scrollTo(0,0);
  }
  function reuse(job) {
    pane("compose");
    el("strategy").value=job.seed==null?"random":"fixed";
    el("batch").value=1;
    el("fastMode").checked=job.fast!==false;
    el("preset").value=job.advanced?"manual":"normal";
    tune(true,job.advanced);
    if(!el("useRewrite").disabled) el("useRewrite").checked=!!job.rewritten;
  }
  function draft() {
    return {...requestBody(),tray:state.tray,first_id:state.first,last_id:state.last,top:state.top,videoMode:state.videoMode,
      batch:val("batch"),strategy:val("strategy"),advanced:advanced(),preset:val("preset"),rewrite:el("useRewrite").checked,
      edited:val("rewriteText"),valid:state.rewriteSig===signature(),agentSeconds:val("agentSeconds")};
  }
  function save() {
    if(!ready) return;
    const raw=JSON.stringify(draft());
    if(raw!==last){
      last=raw;changed=Date.now();
      try{localStorage.setItem(key,raw);el("saved").textContent="草稿已存本机";}catch{el("saved").textContent="本机存储不可用";}
    }
    if(lastCloud!==raw && !writing && Date.now()-changed>1800 && !misses){
      writing=true;
      call("draft",{draft:JSON.parse(raw)}).then(()=>{lastCloud=raw;if(last===raw) el("saved").textContent="草稿已同步";})
        .catch(()=>{el("saved").textContent="草稿待同步";changed=Date.now()+5000;}).finally(()=>writing=false);
    }
  }
  async function restore(d) {
    if(!d?.mode) return toast("没有可以恢复的草稿");
    state.videoMode=d.videoMode || "ref";
    state.imageSize=d.image_size || "1K";
    state.tray=(d.tray||[]).filter(t=>assetById(t.id));
    if(d.mode==="image" && state.tray.length!==(d.tray||[]).length){
      state.tray=[];
      el("prompt").value="";
      return toast("草稿参考图失效，已停止恢复。请重新添加图片。",true);
    }
    state.first=assetById(d.first_id)?d.first_id:null;state.last=assetById(d.last_id)?d.last_id:null;
    state.aspect=d.aspect;state.resolution=d.resolution;state.intensity=d.intensity;
    setTop(d.top==="image" && state.config.config.image?.installed===false?"video":d.top || "video");
    for(const id of ["prompt","seconds","skill","seed","batch","strategy","preset","agentSeconds"]) el(id).value=d[id]??"";
    for(const id of ["seconds","agentSeconds"]) el(id+"Val").textContent=val(id);
    el("fastMode").checked=d.fast!==false;
    el("rewriteText").value=d.edited||"";el("rewriteBox").hidden=!d.edited;
    state.rewriteSig=d.valid?signature():null;
    const oldEdit=state.tray.length && d.mode==="image" && !d.advanced?.dualEngine;
    tune(true,oldEdit?{mask:d.advanced?.mask}:d.advanced);syncSegs();renderTray();renderSlots();renderLibrary();renderHighlight();
    await checkRewriter();
    if(!el("useRewrite").disabled) el("useRewrite").checked=!oldEdit && !!d.rewrite;
    if(state.tray.length!==d.tray.length || (d.first_id&&!state.first) || (d.last_id&&!state.last)) toast("部分参考素材已移除，请重新选择",true);
  }
  async function init() {
    await loadConfig();await loadLibrary();
    let d;
    try{d=JSON.parse(localStorage.getItem(key));}catch{}
    const cloud=await call("draft");
    if(!val("prompt") && (d?.mode || cloud.mode)) await restore(d?.mode?d:cloud);
    ready=true;last=JSON.stringify(draft());lastCloud=last;
    el("saved").textContent="自动保存 · 共用草稿";
  }
  async function submit(body,single=false,exact=false) {
    if(body.mode==="image" && !exact) {
      if(!el("advanced").querySelectorAll("input:invalid").length) body.advanced=advanced();
      else throw Error("请检查高级设置中的采样参数");
    }
    const strategy=exact?"fixed":val("strategy");
    const payload={request:body,count:single?1:+val("batch"),strategy};
    const raw=JSON.stringify(payload);
    let prev;
    try{prev=JSON.parse(sessionStorage.getItem("h3-pending"));}catch{}
    payload.key=prev?.raw===raw?prev.key:crypto.randomUUID();
    try{sessionStorage.setItem("h3-pending",JSON.stringify({raw,key:payload.key}));}catch{}
    const result=await call("submit",payload);
    try{sessionStorage.removeItem("h3-pending");}catch{}
    toast(result.duplicate?"任务已在队列中，无需重复提交":"已加入队列 · "+result.accepted+" 个任务");
    pane("results");
  }
  function offline(e){
    el("offline").hidden=false;
    el("offline").textContent="连接中断，正在重连 · 第 "+(++misses)+" 次 · "+e.message.slice(0,90);
  }
  async function poll(){
    if(!ready) await init();
    return call("queue");
  }
  function sync(data){
    if(misses) {misses=0;toast("已重新连接");checkComfy();}
    el("offline").hidden=true;
    const jobs=new Map(state.jobs.map(j=>[j.id,j]));
    const active=new Set(["queued","running","joining"]);
    const queue=data.items.filter(t=>t.state!=="failed"&&(!jobs.has(t.job)||active.has(jobs.get(t.job).status)));
    const tracked=new Set(queue.map(t=>t.job));
    const legacy=state.jobs.filter(j=>active.has(j.status)&&!tracked.has(j.id));
    const failed=data.items.filter(t=>t.state==="failed"&&!["interrupted","done"].includes(jobs.get(t.job)?.status));
    const n=queue.length+legacy.length;
    el("pending").textContent=n || "";
    el("queueNotice").hidden=!data.notice;
    el("queueNotice").textContent=data.notice;
    const button=(k,label)=>'<button class="pill small" data-q="'+k+'">'+label+'</button>';
    const stages={prepare:"准备素材、加载模型",draw:"生成画面",low:"生成动作与构图",high:"生成画面细节",decode:"解码并保存",join:"正在接回原片"};
    function row(t,j){
      const p=j?.progress;
      const waiting=t?.state==="waiting"||j?.status==="queued"||p?.stage==="queued";
      const status=t?.stopping?"正在停止…":j?.status==="joining"?"正在接回原片":
        t?.state==="starting"?"提交中":waiting?"排队中":t?.state==="failed"?"失败":stages[p?.stage]||"生成中";
      const mode=(t?.mode||j?.mode)==="image"?"图片":"视频";
      const progress=p&&!waiting&&!t?.stopping?'<progress max="100" value="'+Math.max(0,Math.min(100,Number(p.percent)||0))+'" aria-label="生成进度"></progress><small>'+
        esc(p.percent)+'%'+(p.eta>0?" · "+fmtEta(p.eta):"")+'</small>':"";
      const error=t?.error||j?.error;
      let actions="";
      if(t?.state==="failed") actions=button("retry","重试")+button("cancel","移除");
      else if(t?.state==="waiting") actions=button("cancel","取消排队")+button("up","上移")+button("down","下移");
      else if(!t?.stopping&&j?.status!=="joining"){
        actions=button(t?"stop":"stop_job", waiting?"取消排队":"停止生成");
      }
      return '<article data-queue="'+esc(t?.id||j.id)+'"><b>'+status+' · '+mode+'</b><p>'+esc(t?.prompt||j?.prompt||"")+'</p>'+
        progress+(error?'<small class="error">'+esc(error)+'</small>':"")+(actions?'<div class="studioLine">'+actions+'</div>':"")+'</article>';
    }
    const html=[...legacy.map(j=>row(null,j)),...queue.map(t=>row(t,jobs.get(t.job)))].join("")||'<p class="hint">暂无进行中的任务</p>';
    if(html!==lastQueue){lastQueue=html;el("queueList").innerHTML=html;}
    const errors=failed.map(t=>row(t,null)).join("");
    if(errors!==lastFailed){lastFailed=errors;el("failedList").innerHTML=errors;}
    el("failedQueue").hidden=!failed.length;
    if(failed.length)el("failedQueue").querySelector("summary").textContent="失败任务 · "+failed.length;
    else el("failedQueue").open=false;
    grid();
    return !!n;
  }
  const model=j=>j.image?(j.advanced?.base==="sft"?"MOSS SFT":({moss:"Dirty-Moss",qwen:"Noct-Q V4",ph3:"P-H3"}[j.engine]||"旧版图片")):"H3";
  const day=j=>{const d=new Date(j.created*1000);return new Date(d-d.getTimezoneOffset()*60000).toISOString().slice(0,10);};
  const works=()=>state.jobs.filter(j=>j.status==="done"&&(j.image||j.video||j.full_video));
  function gallery(){
    selected.clear();selecting=false;lastGrid="";
    el("works").showModal();grid();
  }
  function grid(){
    if(!el("works").open) return;
    shown=works().filter(j=>!workType||(workType==="star"?j.favorite:workType===(j.image?"image":"video")));
    const ids=new Set(shown.map(j=>j.id));
    for(const id of selected) if(!ids.has(id)) selected.delete(id);
    el("workFilters").querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",b.dataset.type===workType));
    el("bulkWorks").hidden=!selecting;
    el("selectWorks").textContent=selecting?"完成":"选择";
    el("selectWorks").setAttribute("aria-pressed",selecting);
    el("selectWorks").disabled=!shown.length&&!selecting;
    el("total").textContent=shown.length+" 件";
    el("picked").textContent="已选 "+selected.size;
    el("pickAll").textContent=shown.length && shown.length===selected.size?"取消全选":"全选";
    el("pickAll").disabled=!shown.length;
    document.querySelectorAll("[data-bulk]").forEach(b=>b.disabled=!selected.size);
    const sig=JSON.stringify([selecting,shown.map(j=>[j.id,!!j.favorite])]);
    if(sig!==lastGrid){
      lastGrid=sig;
      el("tiles").innerHTML=shown.map(j=>{
        const date=day(j),type=j.image?"图片":"视频";
        return '<article data-work="'+esc(j.id)+'"><button type="button" data-open aria-label="'+
          (selecting?"选择":"查看")+date+'的'+type+'"><span class="workThumb"><img loading="lazy" decoding="async" src="'+media(j)+
          (j.image?"&preview=1":"&poster=1")+'" alt="">'+(!j.image?'<span class="workPlay" aria-hidden="true">▶</span>':"")+
          '</span><span class="workCaption"><span>'+type+'</span><time datetime="'+date+'">'+date+'</time></span></button>'+
          (selecting?'<input aria-label="选择'+date+'的'+type+'" type="checkbox">':"")+'</article>';
      }).join("")||'<p class="worksEmpty">'+({image:"还没有图片",video:"还没有视频",star:"还没有收藏作品"}[workType]||"还没有作品")+'</p>';
    }
    el("tiles").querySelectorAll("input").forEach(a=>{a.checked=selected.has(a.closest("article").dataset.work);});
  }
  async function star(ids,value){
    await call("star",{ids,value});await loadJobs();
  }
  async function bulk(act){
    const ids=[...selected];
    if(!ids.length)return;
    if(act==="star") return star(ids,true);
    if(act==="zip"){
      if(ids.length>100) throw Error("请每次选择不超过 100 件作品");
      const a=document.createElement("a");a.href="api/studio/zip?"+ids.map(id=>"id="+encodeURIComponent(id)).join("&");a.download="H3-works.zip";a.click();return;
    }
    if(act==="delete"&&!confirm("删除选中的 "+ids.length+" 件作品及对应云盘文件？延伸视频将同时删除新片段和完整版，保留素材库副本。"))return;
    let count=0;
    try{
      for(const id of ids){
        if(act==="delete")await api("api/jobs/delete",{id,delete_files:true});
        else await api("api/library/from_job",{id,folder:state.folder});
        selected.delete(id);count++;
      }
      toast("已处理 "+count+" 件作品");
    }finally{await loadJobs();if(act==="lib")await loadLibrary();}
  }
  function show(mode) {
    el("stage").dataset.show=mode;el("split").hidden=mode!=="split";
    el("stage").style.setProperty("--cut",val("split")+"%");
  }
  function workMedia(j, kind){
    workKind=kind|| (j.image?"image":j.full_video?"full_video":"video");
    const url=media(j,workKind);
    el("stage").innerHTML=j.image?'<img class="after" alt="成品" src="'+url+'">':
      '<video playsinline controls preload="metadata" poster="'+url+'&poster=1" src="'+url+'&preview=1"></video>';
    const video=el("stage").querySelector("video");
    if(video) video.addEventListener("error",()=>{video.src=url;},{once:true});
    el("workActions").querySelector("a").href=url+"&download=1";
    const variant=el("workExtras").querySelector('[data-op="variant"]');
    if(variant) variant.textContent=workKind==="full_video"?"看新片段":"看完整版";
  }
  function view(id,list=works()){
    const j=state.jobs.find(j=>j.id===id);if(!j||j.status!=="done")return;
    current=j;browsing=list;
    if(!el("viewer").open) el("viewer").showModal();
    el("position").textContent=(list.findIndex(t=>t.id===id)+1)+" / "+list.length;
    el("prevWork").disabled=el("nextWork").disabled=list.length<2;
    el("workDetails").open=false;
    el("comparison").hidden=true;el("similar").textContent="";show("after");
    el("workActions").innerHTML='<a class="workBtn workPrimary" download>下载原件</a><button class="workBtn" data-op="reuse">复用设置</button>'+
      '<button class="workBtn" data-op="star" aria-pressed="'+Boolean(j.favorite)+'">'+(j.favorite?"已收藏":"收藏")+'</button>';
    el("workExtras").innerHTML=(j.image?'<button class="workBtn" data-op="edit">继续编辑</button><button class="workBtn" data-op="video">转视频</button>':'')+
      (j.image&&j.refs?.length?'<button class="workBtn" data-op="compare">对比原图</button>':'')+
      (j.video&&j.full_video?'<button class="workBtn" data-op="variant"></button>':'')+
      '<button class="workBtn" data-op="copy">复制提示词</button><button class="workBtn" data-op="library">加入素材库</button>'+
      '<button class="workBtn danger" data-op="delete">删除作品</button>';
    workMedia(j);
    el("viewerBody").scrollTop=0;
    const a=j.advanced;
    const extra=a?.mask?" · 局部重绘":a?.hires?" · 二次强度 "+(a.refine??.15):"";
    el("workInfo").textContent=[model(j)+extra,day(j),j.width+" × "+j.height,"种子 "+j.seed,(j.refs?.length||0)+" 张参考",
      j.steps+" 步",a?("CFG "+a.cfg+" · "+a.sampler+" / "+a.scheduler+(j.refs?.length?(j.engine==="qwen"?"":" · 编辑 LoRA "+a.strength)+" · 重绘 "+(a.denoise??1):a.hires?" · 高清重绘":"")):"",
      j.finished?"任务用时 "+Math.max(0,Math.round(j.finished-j.created))+" 秒":""].filter(Boolean).join("  ·  ")+"\n"+(j.final_prompt||j.prompt)+(a?.negative?"\n负面提示词："+a.negative:"");
  }
  async function compareWork(j){
    if(!el("comparison").hidden){show("split");return;}
    const r=await call("compare?id="+encodeURIComponent(j.id));
    if(current!==j||!el("viewer").open||!el("comparison").hidden)return;
    const img=new Image();img.alt="原图";img.className="before";img.src="library/"+r.file.split("/").map(encodeURIComponent).join("/");
    el("stage").append(img);el("comparison").hidden=false;el("split").value=50;show("split");
    el("similar").textContent="左侧原图 · 右侧成品 · 缩略图平均色差 "+r.difference+"%";
    el("stage").scrollIntoView({block:"nearest"});
  }
  function move(n){
    const index=browsing.findIndex(j=>j.id===current.id);
    if(browsing.length) view(browsing[(index+n+browsing.length)%browsing.length].id,browsing);
  }
  async function workAction(op){
    const j=current;
    if(!op||!j)return;
    if(op==="star"){
      await star([j.id],!j.favorite);
      if(current===j){
        current=state.jobs.find(item=>item.id===j.id)||j;
        const button=el("workActions").querySelector('[data-op="star"]');
        button.textContent=current.favorite?"已收藏":"收藏";
        button.setAttribute("aria-pressed",Boolean(current.favorite));
      }
      return;
    }
    if(op==="compare")return compareWork(j);
    if(op==="variant")return workMedia(j,workKind==="full_video"?"video":"full_video");
    if(op==="copy"){
      await navigator.clipboard.writeText(j.final_prompt||j.prompt);
      return toast("已复制提示词");
    }
    if(op==="delete"){
      if(!confirm("删除此作品及对应文件？延伸视频的完整版和新片段会一并删除。素材库副本会保留。"))return;
      await api("api/jobs/delete",{id:j.id,delete_files:true});
      el("viewer").close();
      await loadJobs();
      return toast("已删除作品");
    }
    if(op==="reuse"){
      el("viewer").close();el("works").close();
      return reuseJob(j);
    }
    const item=await api("api/library/from_job",{id:j.id,folder:state.folder});
    if(!assetById(item.id))state.library.unshift(item);
    if(op==="library"){renderLibrary();return toast("已加入素材库");}
    el("viewer").close();el("works").close();pane("compose");
    state.tray=[];state.first=state.last=null;state.aspect="auto";
    if(op==="edit"){setTop("image");addToTray(item.id);}
    else {state.videoMode="frames";setTop("video");state.first=item.id;}
    el("prompt").value="";el("rewriteText").value="";el("rewriteBox").hidden=true;
    renderTray();renderSlots();renderLibrary();renderHighlight();syncSegs();
    toast("已放入"+(op==="edit"?"参考栏":"首帧")+"，填写提示词即可生成");
  }
  function bind(){
    paintBind();
    el("editBase").onchange=()=>{
      el("preset").value="normal";
      tune(true,{base:val("editBase"),mask:advanced().mask});
    };
    el("hires").onchange=()=>{el("refineBox").hidden=!el("hires").checked;};
    pane("compose");
    el("dock").onclick=e=>{const b=e.target.closest("button");if(b)pane(b.dataset.pane);};
    el("openWorks").onclick=gallery;
    el("expandText").onclick=()=>{el("largeText").value=val("prompt");el("writer").showModal();el("largeText").focus();};
    el("applyText").onclick=()=>el("writer").close();
    if(window.visualViewport){
      const resize=()=>{
        if(!matchMedia("(max-width:760px)").matches)return;
        el("writer").style.height=Math.min(0.92*innerHeight,window.visualViewport.height-6)+"px";
        el("writer").style.bottom=Math.max(0,innerHeight-window.visualViewport.height-window.visualViewport.offsetTop)+"px";
      };
      window.visualViewport.addEventListener("resize",resize);
      el("writer").addEventListener("focusin",resize);
    }
    el("largeText").oninput=()=>{el("prompt").value=val("largeText");renderHighlight();markStale();};
    el("preset").onchange=()=>tune(true,{mask:advanced().mask,base:val("editBase")});
    el("defaults").onclick=()=>{el("preset").value="normal";tune(true,{mask:advanced().mask});};
    el("advanced").oninput=e=>{if(e.target.id!=="preset")el("preset").value="manual";};
    el("imgSizeSeg").addEventListener("click",()=>{if(val("preset")==="normal")el("hires").checked=state.imageSize!=="1K";el("refineBox").hidden=!el("hires").checked;});
    el("seed").oninput=()=>{el("strategy").value=val("seed")===""?"random":"fixed";};
    el("queuePanel").onclick=guard(async e=>{
      const button=e.target.closest("[data-q]");
      if(!button||button.disabled)return;
      const action=button.dataset.q;
      const id=button.closest("[data-queue]").dataset.queue;
      if((action==="stop_job"||action==="stop")&&!confirm("取消或停止这条任务？已执行的进度会丢失。"))return;
      button.disabled=true;
      try{await call(action,{id});}
      finally{await loadJobs();button.disabled=false;}
    });
    el("recover").onclick=guard(async()=>{const d=await call("draft");if(confirm("用服务端最近保存的草稿替换当前输入？"))await restore(d);});
    document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>b.closest("dialog").close());
    el("workFilters").onclick=e=>{
      const b=e.target.closest("[data-type]");if(!b)return;
      if(workType!==b.dataset.type){workType=b.dataset.type;grid();el("wall").scrollTop=0;}
    };
    el("selectWorks").onclick=()=>{selecting=!selecting;selected.clear();grid();};
    el("pickAll").onclick=()=>{selected=selected.size===shown.length?new Set():new Set(shown.map(j=>j.id));grid();};
    el("tiles").onclick=guard(async e=>{
      const tile=e.target.closest("article");if(!tile)return;
      const id=tile.dataset.work;
      if(!selecting)return view(id,shown);
      if(e.target.matches("input")?e.target.checked:!selected.has(id))selected.add(id);else selected.delete(id);
      grid();
    });
    document.querySelectorAll("[data-bulk]").forEach(b=>b.onclick=guard(async()=>{
      if(el("works").dataset.busy)return;
      el("works").dataset.busy="1";
      try{await bulk(b.dataset.bulk);}finally{delete el("works").dataset.busy;}
    }));
    el("viewer").onclose=()=>{current=null;el("stage").innerHTML="";};
    el("prevWork").onclick=()=>move(-1);el("nextWork").onclick=()=>move(1);
    let start;
    el("stage").ontouchstart=e=>{start=e.touches.length===1?e.touches[0]:null;};
    el("stage").ontouchend=e=>{const t=e.changedTouches[0];if(start&&current?.image&&Math.abs(t.clientY-start.clientY)<45&&Math.abs(t.clientX-start.clientX)>70)move(t.clientX<start.clientX?1:-1);start=null;};
    el("split").oninput=()=>show("split");
    document.querySelectorAll("[data-show]").forEach(b=>b.onclick=()=>show(b.dataset.show));
    el("workActions").onclick=guard(e=>workAction(e.target.dataset.op));
    el("workExtras").onclick=guard(e=>workAction(e.target.dataset.op));
    setInterval(save,700);
    window.addEventListener("pagehide",save);
    window.addEventListener("online",()=>{loadJobs();checkComfy();});
    document.addEventListener("visibilitychange",()=>{if(document.hidden)save();});
  }
  return {bind,tune,init,submit,reuse,offline,poll,sync};
})();
