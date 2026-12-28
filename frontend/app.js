"use strict";
const $ = id => document.getElementById(id);
const state = {user:null, view:"board", records:[], loadId:0, messageId:null};
const modal = $("modal");
const cats = ["Essentials","Education","Digital help","Accessibility","Community"];
const statuses = {PENDING:"Pending review",OPEN:"Open",CLAIMED:"In progress",COMPLETED:"Completed",REJECTED:"Rejected",CANCELLED:"Cancelled"};
function node(tag, text, cls){const e=document.createElement(tag); if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function toggle(id,show){$(id).classList.toggle("hidden",!show);}
async function api(path,opts={}){
  const method=opts.method||"GET";
  const res=await fetch("/api"+path,{credentials:"same-origin",method,headers:method==="GET"?{}:{"Content-Type":"application/json","X-Civic-Request":"1"},body:opts.body===undefined?undefined:JSON.stringify(opts.body)});
  let data;try{data=await res.json();}catch{throw new Error("Unable to reach CivicBridge. Try again.");}
  if(!res.ok){const err=new Error(data.error||"The request was unsuccessful.");err.status=res.status;throw err;}
  return data;
}
let toastTimer;
function toast(msg){$("toast").textContent=msg;toggle("toast",true);clearTimeout(toastTimer);toastTimer=setTimeout(()=>toggle("toast",false),4200);}
function notice(msg){$("notice").textContent=msg||"";toggle("notice",!!msg);}
function modalError(msg){$("modal-error").textContent=msg||"";toggle("modal-error",!!msg);}
function openModal(title){$("modal-title").textContent=title;$("modal-body").replaceChildren();modalError("");state.messageId=null;if(!modal.open)modal.showModal();return $("modal-body");}
$("close-modal").onclick=()=>modal.close();modal.addEventListener("close",()=>{state.messageId=null;});
function makeButton(text,cls,handler){const b=node("button",text,"button "+cls);b.type="button";b.onclick=handler;return b;}
function formField(label,name,type,props={}){
  const l=node("label",label), input=type==="textarea"?node("textarea"):type==="select"?node("select"):node("input");
  if(type!=="textarea"&&type!=="select")input.type=type;
  input.name=name;input.required=true;
  for(const [k,v] of Object.entries(props)){if(k==="options")v.forEach(x=>{const o=node("option",x);o.value=x;input.append(o);});else input[k]=v;}
  l.append(input);return l;
}
function submit(form,label,handler){
  const b=node("button",label,"button primary");b.type="submit";form.append(b);
  form.onsubmit=async e=>{e.preventDefault();modalError("");b.disabled=true;try{await handler(Object.fromEntries(new FormData(form)));}catch(err){modalError(err.message);}finally{b.disabled=false;}};
}
function authModal(register=false){
  const box=openModal(register?"Join the community":"Welcome back");const form=node("form",undefined,"form");
  if(register)form.append(formField("Display name","display_name","text",{minLength:2,maxLength:40,autocomplete:"nickname"}));
  form.append(formField("Email","email","email",{maxLength:254,autocomplete:"email"}));
  form.append(formField("Password","password","password",{minLength:register?12:1,maxLength:128,autocomplete:register?"new-password":"current-password"}));
  if(register) form.append(node("p","Use at least 12 characters. Choose a display name that does not expose personal details.","hint"));
  submit(form,register?"Create account":"Sign in",async data=>{
    if(register){await api("/register",{method:"POST",body:data});authModal(false);toast("Account created. Sign in to continue.");}
    else{const result=await api("/login",{method:"POST",body:data});state.user=result.user;modal.close();renderAccount();await load();toast("Welcome, "+state.user.display_name+"!");}
  });
  const link=node("button",register?"Already have an account? Sign in":"New here? Create an account","inline-link");link.type="button";link.onclick=()=>authModal(!register);
  box.append(form,link);
}
function renderAccount(){
  const area=$("account");area.replaceChildren();
  toggle("mine-nav",!!state.user);toggle("admin-nav",state.user?.role==="admin");
  if(state.user){
    area.append(node("span",state.user.display_name,"account-name"),makeButton("Sign out","outline",async()=>{try{await api("/logout",{method:"POST"});state.user=null;state.view="board";renderAccount();await navigate("board");toast("Signed out.");}catch(e){toast(e.message);}}));
  }else{area.append(makeButton("Sign in","ghost",()=>authModal()),makeButton("Join community","primary",()=>authModal(true)));}
}
function createRequest(){
  if(!state.user){authModal();return;}
  const box=openModal("Request assistance"),form=node("form",undefined,"form");
  form.append(node("p","Your request is reviewed before it appears on the community board. Do not include phone numbers, exact addresses, or sensitive information.","hint"));
  form.append(formField("Request title","title","text",{minLength:5,maxLength:90,placeholder:"e.g. Books for a school library"}),formField("Category","category","select",{options:cats}),formField("General area","area","text",{minLength:2,maxLength:70,placeholder:"Neighborhood or city only"}),formField("Timing","priority","select",{options:["Flexible","Soon"]}),formField("What assistance do you need?","description","textarea",{minLength:15,maxLength:800,placeholder:"Describe the assistance and any general requirements."}));
  submit(form,"Submit for review",async data=>{await api("/requests",{method:"POST",body:data});modal.close();await navigate("mine");toast("Request submitted for review.");});box.append(form);
}
async function navigate(view){state.view=view;state.records=[];$("search").value="";$("category-filter").value="";document.querySelectorAll("[data-nav]").forEach(b=>b.classList.toggle("active",b.dataset.nav===view));
  const copy={board:["COMMUNITY BOARD","Find a way to help","Browse approved requests and choose an opportunity that fits your skills."],mine:["YOUR ACTIVITY","Track your assistance","Manage requests you created or opportunities you accepted."],admin:["ADMINISTRATION","Review community requests","Review submissions and remove inappropriate published requests."]}[view];
  $("section-kicker").textContent=copy[0];$("section-title").textContent=copy[1];$("section-description").textContent=copy[2];await load();$("workspace").scrollIntoView({behavior:"smooth"});
}
async function load(){
  const id=++state.loadId;
  try{const s=await api("/stats");if(id!==state.loadId)return;$("s-open").textContent=s.open;$("s-progress").textContent=s.in_progress;$("s-completed").textContent=s.completed;
    if(!state.user){state.records=[];renderCards();return;}
    const data=await api("/requests?view="+encodeURIComponent(state.view));if(id!==state.loadId)return;state.records=data.requests;notice("");renderCards();
  }catch(e){if(id!==state.loadId)return;if(e.status===401){state.user=null;state.view="board";renderAccount();await navigate("board");return;}notice(e.message);}
}
function renderCards(){
  const container=$("cards"),empty=$("empty");container.replaceChildren();empty.replaceChildren();
  const term=$("search").value.trim().toLowerCase(),category=$("category-filter").value;
  const items=state.records.filter(r=>(!category||category===r.category)&&(!term||[r.title,r.area,r.description,r.category].join(" ").toLowerCase().includes(term)));
  if(!state.user){empty.append(node("h3","Your next act of kindness starts here."),node("p","Create an account or sign in to browse community requests and offer assistance."),makeButton("Sign in to explore","primary",()=>authModal()));}
  else if(!items.length){const title=state.records.length?"No matching requests":state.view==="admin"?"No requests to review":state.view==="mine"?"You have no activity yet":"No open requests right now";empty.append(node("h3",title),node("p",state.records.length?"Try a different search or category.":"New requests will appear here when available."));if(state.view==="mine")empty.append(makeButton("Create a request","primary",createRequest));}
  toggle("empty",!items.length);
  items.forEach(r=>{
    const card=node("article",undefined,"request-card"),top=node("div",undefined,"card-top");
    top.append(node("span",r.category,"chip"),node("span",statuses[r.status]||r.status,"chip status-"+r.status));
    card.append(top,node("h3",r.title),node("p",r.description));
    const meta=node("div",undefined,"meta");meta.append(node("span","⌖ "+r.area),node("span","◷ "+r.priority),node("span","By "+r.requester_name));card.append(meta);
    const actions=node("div",undefined,"card-actions");
    const own=r.owner_id===state.user?.id, volunteer=r.volunteer_id===state.user?.id;
    function act(label,action,cls="primary"){actions.append(makeButton(label,cls,async()=>{if(["cancel","release","reject","complete","remove"].includes(action)&&!window.confirm("Confirm: "+label+"?"))return;try{await api("/requests/"+r.id+"/action",{method:"POST",body:{action}});toast("Request updated.");await load();}catch(e){toast(e.message);await load();}}));}
    if(state.view==="admin"&&r.status==="PENDING"){act("Approve","approve");act("Reject","reject","danger");}
    if(state.view==="admin"&&["OPEN","CLAIMED"].includes(r.status))act("Remove","remove","danger");
    if(state.view==="admin"||own||volunteer)actions.append(makeButton("Timeline","outline",()=>showTimeline(r)));
    if(r.status==="OPEN"&&!own)act("Offer help","claim");
    if(own&&["PENDING","OPEN","CLAIMED"].includes(r.status))act("Cancel","cancel","danger");
    if(r.status==="CLAIMED"&&volunteer)act("Release","release","outline");
    if(r.status==="CLAIMED"&&own)act("Mark completed","complete");
    if(["CLAIMED","COMPLETED"].includes(r.status)&&(own||volunteer))actions.append(makeButton("Messages","outline",()=>showMessages(r)));
    if(actions.childElementCount)card.append(actions);
    container.append(card);
  });
}
async function showTimeline(r){
  const box=openModal("Request timeline");box.append(node("p",r.title,"hint"));
  try{const d=await api("/requests/"+r.id+"/timeline");const list=node("div",undefined,"messages");d.events.forEach(event=>{const row=node("div",undefined,"message");row.append(node("b",event.action.replace(/^./,c=>c.toUpperCase())),node("p",new Date(event.created_at).toLocaleString()));list.append(row);});box.append(list);}catch(e){modalError(e.message);}
}
async function showMessages(r){
  const box=openModal("Coordinate assistance");state.messageId=r.id;
  box.append(node("p","Only the requester and assigned volunteer can view this conversation. Avoid sharing financial details or sensitive information.","hint"));
  const list=node("div",undefined,"messages");box.append(list);
  async function refresh(){try{const d=await api("/requests/"+r.id+"/messages");if(state.messageId!==r.id)return;list.replaceChildren();if(!d.messages.length)list.append(node("p","No messages yet.","hint"));d.messages.forEach(m=>{const line=node("div",undefined,"message");line.append(node("b",m.display_name),node("p",m.body),node("small",new Date(m.created_at).toLocaleString()));list.append(line);});list.scrollTop=list.scrollHeight;}catch(e){modalError(e.message);}}
  if(r.status==="CLAIMED"){const form=node("form",undefined,"form");form.append(formField("Message","message","textarea",{maxLength:500,placeholder:"Coordinate a safe next step."}));submit(form,"Send message",async data=>{await api("/requests/"+r.id+"/messages",{method:"POST",body:data});form.reset();await refresh();});box.append(form);}
  box.append(makeButton("Refresh messages","outline",refresh));await refresh();
}
$("request-btn").onclick=createRequest;$("explore-btn").onclick=()=>navigate("board");$("refresh-btn").onclick=load;$("search").oninput=renderCards;$("category-filter").onchange=renderCards;
document.querySelectorAll("[data-nav]").forEach(b=>b.onclick=()=>navigate(b.dataset.nav));
(async()=>{try{state.user=(await api("/me")).user;}catch(e){if(e.status!==401)notice(e.message);}renderAccount();await load();})();
setInterval(()=>{if(!document.hidden&&!modal.open)load();},30000);
