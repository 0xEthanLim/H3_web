"use strict";
const Studio = (() => {
  const el = id => document.getElementById(id);
  const val = id => el(id).value;
  const call = (method,body) => api("api/studio/"+method,body);
  const guard = fn => async (...args) => {try {await fn(...args);} catch(e){toast(e.message,true);}};
  const key = "h3-lite-draft-v1";
  const media = (j,k) => "api/jobs/media?id="+encodeURIComponent(j.id)+"&kind="+(k || (j.image?"image":j.full_video?"full_video":"video"));
  let ready=false, last="", lastCloud="", changed=0, writing=false, tuned="", queue=[], misses=0, current=null, browsing=[], shown=[], selected=new Set(), lastGrid="";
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
  async function retry(job){
    const task=queue.find(t=>t.job===job.id && t.state==="failed");
    if(task) await call("retry",{id:task.id});
    else {
      const req={};
      for(const k of ["prompt","final_prompt","mode","aspect","tray","image_size","seconds","resolution","intensity","skill","seed","first_id","last_id","fast","advanced"]) req[k]=job[k];
      await submit(req,true,true);
    }
    await loadJobs();
  }
  function offline(e){
    el("offline").hidden=false;
    el("offline").textContent="连接中断，正在重连 · 第 "+(++misses)+" 次 · "+e.message.slice(0,90);
  }
  async function poll(){
    if(!ready) await init();
    const data=await call("queue");
    if(misses) {misses=0;toast("已重新连接");checkComfy();}
    el("offline").hidden=true;
    queue=data.items;
    const n=queue.filter(t=>t.state!=="failed").length;
    el("pending").textContent=n || "";
    el("queuePanel").hidden=!queue.length&&!data.notice;
    el("queueTitle").textContent=data.notice || "生成队列 · "+n+" 项进行中或等待中";
    const button=(k,label)=>'<button class="pill small" data-q="'+k+'">'+label+'</button>';
    const html=queue.map(t=>'<div data-queue="'+t.id+'"><b>'+({waiting:"等待",running:"生成中",starting:"提交中",failed:"失败"})[t.state]+' · '+(t.mode==="image"?(t.base==="qwen"?"Noct-Q V4":t.base==="sft"?"MOSS SFT":"Dirty-Moss"):"视频")+'</b> '+esc(t.prompt)+'<small> #'+esc(t.seed)+'</small>'+
      (t.error?'<div class="error">'+esc(t.error)+'</div>':'')+
      (t.state==="waiting"?button("up","上移")+button("down","下移")+button("cancel","取消"):t.state==="failed"?button("retry","重试")+button("cancel","移除"):t.stopping?" · 正在停止…":button("stop","停止生成"))+'</div>').join("");
    if(el("queueList").innerHTML!==html) el("queueList").innerHTML=html;
  }
  const model=j=>j.image?(j.advanced?.base==="sft"?"MOSS SFT":({moss:"Dirty-Moss",qwen:"Noct-Q V4",ph3:"P-H3"}[j.engine]||"旧版图片")):"H3";
  const day=j=>{const d=new Date(j.created*1000);return new Date(d-d.getTimezoneOffset()*60000).toISOString().slice(0,10);};
  const works=()=>state.jobs.filter(j=>j.status==="done"&&(j.image||j.video||j.full_video));
  function gallery(){
    selected.clear();lastGrid="";
    el("works").showModal();grid();
  }
  function grid(){
    if(!el("works").open) return;
    const all=works(),filter=val("filterType"),query=val("searchWorks").toLowerCase(),m=val("filterModel");
    const keys=Array.from(new Set(all.map(model)));
    if(keys.join()!==el("filterModel").dataset.keys){
      el("filterModel").dataset.keys=keys.join();
      el("filterModel").innerHTML='<option value="">全部模型</option>'+keys.map(v=>'<option>'+v+'</option>').join("");
      if(keys.includes(m)) el("filterModel").value=m;
    }
    shown=all.filter(j=>(!filter||(filter==="star"?j.favorite:filter===(j.image?"image":"video")))&&
      (!val("filterModel")||model(j)===val("filterModel"))&&(!val("filterDay")||day(j)===val("filterDay"))&&
      [j.prompt,j.final_prompt,j.seed].join(" ").toLowerCase().includes(query));
    const ids=new Set(shown.map(j=>j.id));
    for(const id of selected) if(!ids.has(id)) selected.delete(id);
    el("total").textContent=shown.length+" 件";
    el("picked").textContent="已选 "+selected.size;
    el("pickAll").textContent=shown.length && shown.length===selected.size?"取消全选":"全选";
    document.querySelectorAll("[data-bulk]").forEach(b=>b.disabled=!selected.size);
    const sig=JSON.stringify(shown.map(j=>[j.id,!!j.favorite]));
    if(sig!==lastGrid){
      lastGrid=sig;
      el("tiles").innerHTML=shown.map(j=>'<article data-work="'+esc(j.id)+'"><button data-open><img loading="lazy" style="--ratio:'+Math.max(0.45,Math.min(2,(Number(j.width)/Number(j.height))||1))+'" src="'+media(j)+(j.image?"&preview=1":"&poster=1")+'" alt="'+model(j)+'"><span>'+model(j)+' · '+day(j)+'</span></button><input aria-label="选择作品" type="checkbox"><button data-star aria-label="收藏">'+(j.favorite?"★":"☆")+'</button></article>').join("")||'<p>暂无符合条件的作品</p>';
    }
    el("tiles").querySelectorAll("article").forEach(a=>{a.querySelector("input").checked=selected.has(a.dataset.work);});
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
  function view(id,list=works()){
    const j=state.jobs.find(j=>j.id===id);if(!j)return;
    current=j;browsing=list;
    if(!el("viewer").open) el("viewer").showModal();
    el("position").textContent=(list.findIndex(t=>t.id===id)+1)+" / "+list.length;
    const url=media(j);
    el("comparison").hidden=true;el("similar").textContent="";show("after");
    el("stage").innerHTML=j.image?'<img class="after" alt="成品" src="'+url+'">':'<video playsinline controls src="'+url+'&preview=1"></video>';
    const a=j.advanced;
    const extra=a?.mask?" · 局部重绘":a?.hires?" · 二次强度 "+(a.refine??.15):"";
    el("workInfo").textContent=[model(j)+extra,day(j),j.width+" × "+j.height,"种子 "+j.seed,(j.refs?.length||0)+" 张参考",
      j.steps+" 步",a?("CFG "+a.cfg+" · "+a.sampler+" / "+a.scheduler+(j.refs?.length?(j.engine==="qwen"?"":" · 编辑 LoRA "+a.strength)+" · 重绘 "+(a.denoise??1):a.hires?" · 高清重绘":"")):"",
      j.finished?"任务用时 "+Math.max(0,Math.round(j.finished-j.created))+" 秒":""].filter(Boolean).join("  ·  ")+"\n"+(j.final_prompt||j.prompt)+(a?.negative?"\n负面提示词："+a.negative:"");
    el("workActions").innerHTML='<button class="pill yellow" data-op="star">'+(j.favorite?"取消收藏":"收藏")+'</button><button class="pill" data-op="reuse">复用设置</button><a class="pill" href="'+url+'&download=1" download>下载原件</a>'+
      (j.image?'<button class="pill" data-op="edit">继续编辑</button><button class="pill" data-op="video">转视频</button>':'');
    if(j.image && j.refs?.length) call("compare?id="+encodeURIComponent(j.id)).then(r=>{
      if(current!==j)return;
      const img=new Image();img.alt="原图";img.className="before";img.src="library/"+r.file.split("/").map(encodeURIComponent).join("/");
      el("stage").append(img);el("comparison").hidden=false;el("split").value=50;show("split");
      el("similar").textContent="左侧原图 · 右侧成品　缩略图平均色差 "+r.difference+"%"+(r.difference<1?"　与原图高度相似，请核对编辑指令和参数。":"");
    }).catch(e=>{if(current===j)el("workInfo").textContent+="\n无法对比 · "+e.message;});
  }
  function move(n){
    const index=browsing.findIndex(j=>j.id===current.id);
    if(browsing.length) view(browsing[(index+n+browsing.length)%browsing.length].id,browsing);
  }
  async function workAction(op){
    const j=current;
    if(op==="star"){
      await star([j.id],!j.favorite);
      return view(j.id,browsing);
    }
    if(!op)return;
    el("viewer").close();el("works").close();pane("compose");
    if(op==="reuse")return reuseJob(j);
    const item=await api("api/library/from_job",{id:j.id,folder:state.folder});
    if(!assetById(item.id))state.library.unshift(item);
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
    el("queueList").onclick=guard(async e=>{
      const action=e.target.dataset.q;
      if(!action)return;
      const id=e.target.closest("[data-queue]").dataset.queue;
      if(action==="stop"&&!confirm("停止这条任务？本次生成进度会丢失，后续任务将继续。"))return;
      await call(action,{id});
      await loadJobs();
    });
    el("recover").onclick=guard(async()=>{const d=await call("draft");if(confirm("用服务端最近保存的草稿替换当前输入？"))await restore(d);});
    document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>b.closest("dialog").close());
    for(const id of ["searchWorks","filterDay","filterModel","filterType"])el(id).oninput=grid;
    el("pickAll").onclick=()=>{selected=selected.size===shown.length?new Set():new Set(shown.map(j=>j.id));grid();};
    el("tiles").onclick=guard(async e=>{
      const id=e.target.closest("article")?.dataset.work;if(!id)return;
      if(e.target.closest("[data-open]"))return view(id,shown);
      if(e.target.closest("[data-star]"))return star([id],!shown.find(j=>j.id===id).favorite);
      if(e.target.checked)selected.add(id);else selected.delete(id);grid();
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
    setInterval(save,700);
    window.addEventListener("pagehide",save);
    window.addEventListener("online",()=>{loadJobs();checkComfy();});
    document.addEventListener("visibilitychange",()=>{if(document.hidden)save();});
  }
  return {bind,tune,init,submit,retry,reuse,view,offline,poll,sync:grid,get active(){return queue.some(t=>t.state!=="failed");}};
})();
