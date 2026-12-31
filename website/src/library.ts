import { checkPlan, type Plan } from './survey.ts';

export type Store = 'device' | 'account';
export type Entry = {id:string;revision:number;updated_at:string;plan:Plan};
export type Origin = {store:Store;id:string;revision:number};
export const locationOf=(entry:Entry,store:Store):Origin=>({id:entry.id,revision:entry.revision,store});
const conflict='This draft changed or was deleted elsewhere. Open the latest version or save your changes as a new copy.';
const invalid='A saved draft has an unsupported format. Your other drafts are still available.';
const unavailable='Device storage is unavailable. Download a draft file to keep your work.';
function entry(row:Entry):Entry {
  if(!row||typeof row.id!=='string'||!/^[a-f0-9-]{36}$/.test(row.id)||!Number.isInteger(row.revision)||
    row.revision<1||!Number.isFinite(Date.parse(row.updated_at)))throw Error(invalid);
  return {id:row.id,revision:row.revision,updated_at:row.updated_at,plan:checkPlan(row.plan)};
}

export type LibraryList={items:Entry[];unreadable:number};
function readable(rows:Entry[]):LibraryList {
  const items:Entry[]=[];
  for(const row of rows)try{items.push(entry(row));}catch{/* Keep incompatible versions intact. */}
  items.sort((a,b)=>Date.parse(b.updated_at)-Date.parse(a.updated_at));
  return {items,unreadable:rows.length-items.length};
}

// One read/write transaction covers both checking the revision and committing.
// No account records or login credentials are persisted in IndexedDB.
function device<T>(mode:IDBTransactionMode,action:(store:IDBObjectStore,done:(result:T)=>void,fail:(reason:string)=>void)=>void){
  return new Promise<T>((resolve,reject)=>{
    let opening:IDBOpenDBRequest;
    try{opening=indexedDB.open('odp-web-surveys',1);}catch{reject(Error(unavailable));return;}
    opening.onupgradeneeded=()=>opening.result.createObjectStore('sketches',{keyPath:'id'});
    opening.onerror=()=>reject(Error(unavailable));
    opening.onsuccess=()=>{
      const db=opening.result;
      let result:T, message=unavailable;
      try {
        const tx=db.transaction('sketches',mode);
        tx.oncomplete=()=>{db.close();resolve(result);};
        tx.onabort=()=>{db.close();reject(Error(message));};
        action(tx.objectStore('sketches'),x=>result=x,reason=>{message=reason;tx.abort();});
      } catch {db.close();reject(Error(unavailable));}
    };
  });
}
function deviceChange(previous:Origin|null,plan:Plan|null){
  return device<Entry|null>('readwrite',(store,done,fail)=>{
    const id=previous?.id??crypto.randomUUID();
    const request=store.get(id);
    request.onsuccess=()=>{
      if(previous?request.result?.revision!==previous.revision:!!request.result){fail(conflict);return;}
      if(plan){
        const row={id,revision:(previous?.revision??0)+1,updated_at:new Date().toISOString(),plan};
        store.put(row);
        done(row);
      }else{store.delete(id);done(null);}
    };
  });
}

// Official Supabase Auth and PostgREST HTTP endpoints. Only a publishable key
// goes in the static build. Login state lives in this tab's JS memory.
const url=import.meta.env.VITE_SUPABASE_URL as string|undefined;
const key=import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY as string|undefined;
export const enabled=!!url&&!!key;
type Session={username:string;access_token:string;refresh_token:string;expires_at:number};
let current:Session|null=null;
let renewing:Promise<Session>|undefined;
export const username=()=>current?.username??null;
const signedOut='Sign in to use your account library. Your open draft is still in this tab.';
const offline='Could not reach your account. Keep a file copy and refresh the library before trying again.';
export const usernameRule='[a-zA-Z][a-zA-Z0-9_\\-]{3,29}';
export function checkPassword(password:string) {
  if(Array.from(password).length<12||new TextEncoder().encode(password).length>72)
    throw Error('Use at least 12 characters and no more than 72 UTF-8 bytes.');
}
class RequestError extends Error {
  constructor(message:string,readonly status:number){super(message);}
}
async function request<T>(path:string, method:string, body:unknown, token?:string):Promise<T>{
  if(!url||!key)throw Error('Accounts are unavailable in this build. Save on this device or export a file.');
  let res:Response;
  try{
    res=await fetch(url+path,{method,cache:'no-store',credentials:'omit',redirect:'error',
      referrerPolicy:'no-referrer',signal:AbortSignal.timeout(24000),
      headers:{apikey:key,'Content-Type':'application/json',Prefer:'return=representation',
        ...(token?{Authorization:'Bearer '+token}:{})},
      body:body===undefined?undefined:JSON.stringify(body)});
  }catch{throw Error(offline);}
  let json;
  try{const raw=await res.text();json=raw?JSON.parse(raw):null;}catch{throw Error(offline);}
  if(!res.ok){
    let message=offline;
    if(res.status===429)message='Too many requests. Wait a few minutes and try again.';
    else if(path.includes('grant_type=password'))message='Check the username and password and try again.';
    else if(path.includes('signup'))message='Could not register that username. Try another name or sign in.';
    else if(res.status===401||res.status===403||path.includes('refresh_token'))message=signedOut;
    else if(res.status===409)message=conflict;
    else if(res.status===400)message='The service declined this change. Check your entries and try again.';
    throw new RequestError(message,res.status);
  }
  return json as T;
}
const auth='/auth/v1/', rest='/rest/v1/survey_plans';
function session(name:string,reply:Session){
  if(!reply?.access_token||!reply?.refresh_token||!Number.isFinite(reply.expires_at))
    throw Error('No sign-in session was returned. Check the account configuration.');
  return {username:name,access_token:reply.access_token,refresh_token:reply.refresh_token,expires_at:reply.expires_at};
}
async function login(name:string,password:string,signup=false){
  const user=name.trim().toLowerCase();
  if(!/^[a-z][a-z0-9_-]{3,29}$/.test(user))throw Error('Use 4 to 30 letters, numbers, underscores or hyphens, starting with a letter.');
  checkPassword(password);
  // No mailbox is collected. An Auth hook restricts signups to these internal aliases.
  const reply=await request<Session>(auth+(signup?'signup':'token?grant_type=password'),'POST',
    {email:user+'@opendroneplanner.invalid',password});
  return session(user,reply);
}
export async function signIn(name:string,password:string,signup=false){
  if(current)throw Error('Sign out before changing accounts.');
  current=await login(name,password,signup);
}
function expire(old:Session){
  if(current!==old)return;
  current=null;
  window.dispatchEvent(new Event('odp-expired'));
}
async function active(){
  const old=current;
  if(!old)throw Error(signedOut);
  if(old.expires_at*1000>Date.now()+90000)return old;
  return renewing??=request<Session>(auth+'token?grant_type=refresh_token','POST',{refresh_token:old.refresh_token})
    .then(reply=>{
      if(current!==old)throw Error(signedOut);
      return current=session(old.username,reply);
    }).catch(err=>{
      if(err instanceof RequestError&&[400,401,403].includes(err.status))expire(old);
      throw err;
    }).finally(()=>{renewing=undefined;});
}
export async function signOut(){
  const old=current;
  current=null;
  if(!old)return;
  try{await request(auth+'logout?scope=local','POST',{},old.access_token);}
  catch{throw Error('Signed out in this tab. The server could not confirm revocation.');}
}
export async function closeAccount(password:string){
  if(!current)throw Error(signedOut);
  const verified=await login(current.username,password);
  await request('/rest/v1/rpc/delete_my_account','POST',{},verified.access_token);
  current=null;
}

type Remote=Entry&{slot:number};
const predicate=(previous:Origin)=>'?id=eq.'+encodeURIComponent(previous.id)+'&revision=eq.'+previous.revision;
async function query(path:string,method:string,body?:unknown){
  const caller=await active();
  let rows:Remote[];
  try{rows=await request<Remote[]>(rest+path,method,body,caller.access_token);}
  catch(e){
    if(e instanceof RequestError&&e.status===401)expire(caller);
    throw e;
  }
  if(current!==caller)throw Error(signedOut);
  if(!Array.isArray(rows))throw Error(offline);
  return rows;
}
export async function list(store:Store):Promise<LibraryList>{
  if(store==='device')return device('readonly',(table,done)=>{
    const items=table.getAll();
    items.onsuccess=()=>done(readable(items.result));
  });
  return readable(await query('?select=id,slot,revision,updated_at,plan','GET'));
}
export async function save(store:Store,original:Origin|null,value:Plan):Promise<Entry>{
  const plan=checkPlan(value);
  if(original&&original.store!==store)throw Error('Save a new copy in this library.');
  if(store==='device')return (await deviceChange(original,plan))!;
  let rows:Remote[];
  if(original)rows=await query(predicate(original),'PATCH',{plan});
  else {
    const all=await query('?select=slot','GET');
    const taken=new Set(all.map(row=>row.slot));
    const slot=Array.from({length:50},(_,i)=>i+1).find(i=>!taken.has(i));
    if(!slot)throw Error('Your 50 account slots are full. Back up a draft and delete it to make room.');
    rows=await query('','POST',{slot,plan});
  }
  if(rows.length!==1)throw Error(conflict);
  return entry(rows[0]);
}
export async function erase(original:Origin){
  if(original.store==='device')await deviceChange(original,null);
  else if((await query(predicate(original),'DELETE')).length!==1)throw Error(conflict);
}
