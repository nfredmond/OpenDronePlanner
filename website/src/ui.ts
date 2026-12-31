import { icon } from '../../web/src/icons';
import { $, esc } from '../../web/src/workspace';
import { closeAccount, enabled, signIn, signOut, username, usernameRule } from './library.ts';

export const message=(e:unknown)=>e instanceof Error?e.message:'Please try again.';
let timer:number;
export function notice(text:string,error=false){
  clearTimeout(timer);
  const node=$('alerts');
  node.textContent=text;node.className=error?'bad':'';
  timer=window.setTimeout(()=>node.textContent='',error?11000:5800);
}
export function sheet(title:string,html:string,cls=''){
  const dialog=document.createElement('dialog');
  const label='sheet-'+crypto.randomUUID();
  dialog.className='sheet '+cls;
  dialog.setAttribute('aria-labelledby',label);
  dialog.innerHTML=`<header><h2 id="${label}">${esc(title)}</h2><button type="button" aria-label="Close" class="x">${icon('close',18)}</button></header>
    <div class="sheet-body">${html}</div>`;
  dialog.querySelector<HTMLButtonElement>('.x')!.onclick=()=>dialog.close();
  dialog.addEventListener('close',()=>dialog.remove(),{once:true});
  document.body.append(dialog);
  dialog.showModal();
  return dialog;
}
export function lock(dialog:HTMLDialogElement,busy:boolean){
  dialog.toggleAttribute('aria-busy',busy);
  dialog.oncancel=busy?event=>event.preventDefault():null;
  for(const button of dialog.querySelectorAll<HTMLButtonElement>('button')){
    if(busy&&!button.disabled){button.disabled=true;button.dataset.locked='';}
    if(!busy&&button.hasAttribute('data-locked')){button.disabled=false;delete button.dataset.locked;}
  }
}
export function ask(title:string,description:string,verb:string,danger=false){
  return new Promise<boolean>(resolve=>{
    const dialog=sheet(title,`<p>${esc(description)}</p><div class="actions">
      <button class="cancel" autofocus>Cancel</button><button class="accept ${danger?'danger':'primary'}">${esc(verb)}</button></div>`);
    dialog.querySelector<HTMLButtonElement>('.cancel')!.onclick=()=>dialog.close();
    dialog.querySelector<HTMLButtonElement>('.accept')!.onclick=()=>dialog.close('yes');
    dialog.addEventListener('close',()=>resolve(dialog.returnValue==='yes'));
  });
}
export function showPrivacy(){
  sheet('Privacy and saved work',`
    <p>OpenDronePlanner serves this website from Vercel. As with any hosted page, the host receives technical request information such as your IP address. This site has no advertising or tracking scripts.</p>
    <h3>This device</h3>
    <p>The web planner works without signing in. Saving on this device stores the named sketch in this browser. Anyone using this browser profile can open it. Clearing site data can erase it. Download a backup for work you need to keep.</p>
    <p>Rehearsals, practice measurements and phone CSV calculations run in this tab. The logger only starts after you request it and approve location access. Your device may use network location services. Treat the downloaded files as private.</p>
    <h3>Online maps</h3>
    <p>If you request a street map, your browser asks OpenStreetMap for tiles. This reveals your IP address and the general area in view. The boundary itself stays in the planner. You can import a GeoJSON polygon without loading tiles.</p>
    <h3>Optional account</h3>
    <p>Supabase in the western United States handles sign-in and saved account drafts. It receives a username encoded as an internal alias, a password over HTTPS and technical session details. Sign-in state stays in this tab until you sign out or reload. There is no email or password recovery service.</p>
    <p>Only <b>Save to account</b> stores your sketch online. This includes its name, dimensions, camera and survey settings and any exact boundary coordinates. Use a non-sensitive name. Only save locations you have permission to store. Database permissions restrict drafts to the owner. The service operator administers the database.</p>
    <p>Delete individual sketches in Saved drafts or remove your account and its sketches under Account. Provider logs and backups may persist under the provider’s retention policies. Local copies and downloaded files are separate.</p>
    <p><a href="https://supabase.com/privacy" rel="noopener" target="_blank">Supabase privacy</a> · <a href="https://vercel.com/legal/privacy-policy" rel="noopener" target="_blank">Vercel privacy</a> · <a href="https://osmfoundation.org/wiki/Privacy_Policy" rel="noopener" target="_blank">OpenStreetMap privacy</a></p>`);
}
export function accountChanged(expired=false){
  const name=username(),btn=$('account');
  btn.querySelector('span')!.textContent=name??'Sign in';
  btn.setAttribute('aria-label',name?'Account for '+name:'Sign in');
  btn.title=name?'Account for '+name:'Sign in';
  window.dispatchEvent(new CustomEvent('odp-account',{detail:{expired}}));
}
export function openAccount(done?:()=>void){
  if(!enabled){
    sheet('Local build','<p>This copy has no account service. Save sketches in this browser or download a draft file.</p>');return;
  }
  const user=username();
  if(user){
    const dialog=sheet('Your account',`<p>Signed in as <b>${esc(user)}</b> for this tab. An account can hold 50 drafts. Keep a backup of important work.</p>
      <button class="primary wide" id="to-drafts">Open saved drafts</button>
      <div class="actions"><button class="inline" id="account-privacy">Privacy</button><button id="logout">Sign out</button></div>
      <details><summary>Delete account</summary><div>
        <p>Remove your username and all account drafts. Files and drafts saved on this device remain.</p>
        <form id="delete-account"><label class="field">Current password<input type="password" autocomplete="current-password" required></label>
        <button type="submit" class="danger">Delete account…</button></form></div></details>
        <p role="alert" class="error"></p>`);
    $('account-privacy').onclick=showPrivacy;
    $('to-drafts').onclick=()=>{dialog.close();window.dispatchEvent(new Event('odp-library'));};
    async function leave(password?:string){
      const removing=password!==undefined;
      const guard=new Event('odp-discard',{cancelable:true});
      if(!window.dispatchEvent(guard))return;
      if(removing&&!await ask('Delete this account?',`Delete ${user} and all its online drafts permanently? This cannot be undone.`,'Delete permanently',true))return;
      lock(dialog,true);
      try{
        if(removing)await closeAccount(password);
        else await signOut();
        notice(removing?'Account and online drafts deleted.':'Signed out of this tab.');
      }catch(e){
        if(username())dialog.querySelector('.error')!.textContent=message(e);
        else notice(message(e),true);
      }finally{
        if(!username()){dialog.close();accountChanged();}else lock(dialog,false);
      }
    }
    $('logout').onclick=()=>void leave();
    $('delete-account').onsubmit=event=>{
      event.preventDefault();
      const field=dialog.querySelector('input')!;
      const secret=field.value; field.value='';
      void leave(secret);
    };
    return;
  }
  const dialog=sheet('Sign in',`<div id="signin-form"></div>`);
  function view(create:boolean){
    const box=dialog.querySelector('#signin-form')!;
    dialog.querySelector('h2')!.textContent=create?'Create an account':'Sign in';
    box.innerHTML=`<p>${create?'Save up to 50 sketches and open them on another device.':'Open the drafts you saved to your account. Signing in lasts until you reload or close this tab.'}</p>
      <form><label class="field">Username<input required name="username" maxlength="30" minlength="4" autocapitalize="none" spellcheck="false" autocomplete="username" pattern="${usernameRule}" aria-describedby="name-rule"></label>
      <p id="name-rule">${create?'Use 4 to 30 letters, digits, underscores or hyphens. Start with a letter.':'Use your OpenDronePlanner username.'}</p>
      <label class="field">Password<input name="password" type="password" minlength="12" required autocomplete="${create?'new':'current'}-password"></label>
      ${create?'<label class="field">Confirm password<input name="confirm" type="password" required autocomplete="new-password"></label><p class="caution">Use at least 12 characters. Save your password securely. We do not collect email addresses, so there is no email reset.</p>':''}
      <p class="error" role="alert"></p>
      <button class="primary wide" type="submit">${create?'Create account':'Sign in'}</button>
      </form>
      <div class="actions"><button class="inline" data-info>Privacy</button><button data-toggle>${create?'I have an account':'Create account'}</button></div>`;
    const form=box.querySelector('form')!;
    const name=form.querySelector<HTMLInputElement>('[name=username]')!;
    box.querySelector<HTMLButtonElement>('[data-info]')!.onclick=showPrivacy;
    box.querySelector<HTMLButtonElement>('[data-toggle]')!.onclick=()=>view(!create);
    form.onsubmit=async e=>{
      e.preventDefault();lock(dialog,true);
      const hint=box.querySelector('.error')!;
      hint.textContent='';
      try{
        const inputs=new FormData(form),secret=String(inputs.get('password')??'');
        if(create&&secret!==inputs.get('confirm'))throw Error('The two passwords differ.');
        await signIn(name.value,secret,create);
        form.reset();dialog.close();accountChanged();
        if(done)done();else notice(create?'Account created. Choose Save to account to keep a draft online.':'Signed in as '+username()+'.');
      }catch(e){hint.textContent=message(e);}
      finally{lock(dialog,false);}
    };
    name.focus();
  }
  view(false);
}
