import React,{useEffect,useState} from 'react';
import {Plus,RefreshCw,LockKeyhole,ShieldCheck,UserRoundCheck,UserRoundX,X} from 'lucide-react';

export default function AdminUsers({req,logout}){
 const [users,setUsers]=useState([]),[loading,setLoading]=useState(true),[listError,setListError]=useState(''),[notice,setNotice]=useState('');
 const [action,setAction]=useState(null),[form,setForm]=useState({}),[saving,setSaving]=useState(false),[error,setError]=useState('');
 async function load(){
  setLoading(true);setListError('');
  try{setUsers(await req('/admin/users'))}catch(e){setListError(e.message)}finally{setLoading(false)}
 }
 useEffect(()=>{let live=true;req('/admin/users').then(r=>{if(live){setUsers(r);setLoading(false)}}).catch(e=>{if(live){setListError(e.message);setLoading(false)}});return()=>{live=false}},[]);
 function open(kind,target=null){setError('');setNotice('');setForm({name:'',email:'',password:'',confirmation:'',current_password:''});setAction({kind,target})}
 function close(){if(saving)return;setAction(null);setForm({});setError('')}
 const field=(name,label,type='text',options={})=><label key={name}>{label}<input name={name} type={type} value={form[name]||''} onChange={e=>setForm(f=>({...f,[name]:e.target.value}))} required {...options}/></label>;
 async function submit(e){
  e.preventDefault();if(saving)return;setError('');
  if(action.kind!=='status'&&form.password!==form.confirmation){setError('As senhas não coincidem.');return}
  setSaving(true);
  try{
   if(action.kind==='create'){
    await req('/admin/users',{method:'POST',body:{name:form.name,email:form.email,password:form.password,current_password:form.current_password}});
    setNotice('Administrador cadastrado com sucesso.');
   }else if(action.kind==='password'){
    const result=await req('/admin/users/'+action.target.id+'/password',{method:'POST',body:{password:form.password,current_password:form.current_password}});
    if(result.current_session_revoked){setAction(null);setForm({});logout();return}
    setNotice('Senha redefinida. As sessões anteriores foram encerradas.');
   }else{
    await req('/admin/users/'+action.target.id+'/status',{method:'PATCH',body:{active:!action.target.active,current_password:form.current_password}});
    setNotice(action.target.active?'Acesso bloqueado. As sessões anteriores foram encerradas.':'Acesso reativado.');
   }
   setAction(null);setForm({});await load();
  }catch(e){setError(e.message)}finally{setSaving(false)}
 }
 const title=action?.kind==='create'?'Novo administrador':action?.kind==='password'?'Redefinir senha':action?.target?.active?'Bloquear acesso':'Reativar acesso';
 return <>
  {notice&&<div className="success" role="status">{notice}</div>}
  <section className="panel">
   <div className="section-title"><h2>Usuários do sistema</h2><div className="actions" style={{margin:0}}><button className="secondary" disabled={loading} onClick={load}><RefreshCw size={15}/> Atualizar lista</button><button className="primary" onClick={()=>open('create')}><Plus size={17}/> Novo usuário</button></div></div>
   <p>Administradores têm acesso completo a todos os módulos, inclusive ao gerenciamento de usuários.</p>
   {listError&&<div className="error" role="alert">{listError}</div>}
   <div className="table-scroll"><table><thead><tr><th>Nome</th><th>E-mail de acesso</th><th>Perfil</th><th>Situação</th><th>Ações</th></tr></thead>
    <tbody>{users.map(u=><tr key={u.id}>
      <td><b>{u.name||'Administrador'}</b>{u.is_current&&<small style={{display:'block',color:'var(--muted)',marginTop:4}}>Sua conta</small>}</td>
      <td>{u.email}</td><td><span className="status active"><ShieldCheck size={13} style={{marginRight:5}}/> Administrador</span></td>
      <td><span className={'status '+(u.active?'available':'overdue')}>{u.active?'Ativo':'Bloqueado'}</span></td>
      <td><div className="actions" style={{margin:0}}>
       <button className="icon secondary" type="button" title="Redefinir senha" aria-label={'Redefinir senha de '+u.email} onClick={()=>open('password',u)}><LockKeyhole size={16}/></button>
       {!u.is_current&&<button className="icon secondary" type="button" title={u.active?'Bloquear acesso':'Reativar acesso'} aria-label={(u.active?'Bloquear ':'Reativar ')+u.email} onClick={()=>open('status',u)}>{u.active?<UserRoundX size={17} color="#b42332"/>:<UserRoundCheck size={17} color="#087044"/>}</button>}
      </div></td>
     </tr>)}
     {users.length===0&&<tr><td colSpan={5} className="empty">{loading?'Carregando usuários…':'Nenhum usuário encontrado.'}</td></tr>}
    </tbody></table></div>
  </section>
  {action&&<div className="overlay"><form className="panel modal" role="dialog" aria-modal="true" aria-labelledby="hc-admin-dialog-title" onSubmit={submit}>
    <div className="section-title"><h2 id="hc-admin-dialog-title">{title}</h2><button type="button" className="icon secondary" aria-label="Fechar" disabled={saving} onClick={close}><X size={17}/></button></div>
    {action.target&&<p><b>{action.target.name||action.target.email}</b>{action.target.name&&<><br/>{action.target.email}</>}</p>}
    {action.kind==='create'&&<>
      {field('name','Nome completo','text',{maxLength:160,minLength:2,autoComplete:'off'})}
      {field('email','E-mail de acesso','email',{maxLength:254,autoComplete:'off'})}
      <p><ShieldCheck size={15} style={{verticalAlign:'middle'}}/> Perfil: Administrador — acesso total.</p>
    </>}
    {action.kind!=='status'&&<>
      {field('password',action.kind==='create'?'Senha inicial':'Nova senha','password',{minLength:12,maxLength:300,autoComplete:'new-password',placeholder:'Mínimo de 12 caracteres'})}
      {field('confirmation','Confirme a senha','password',{minLength:12,maxLength:300,autoComplete:'new-password'})}
      {action.kind==='password'&&<p>As sessões anteriores desta conta serão encerradas. {action.target.is_current?'Você precisará entrar novamente.':''}</p>}
    </>}
    {action.kind==='status'&&<p>{action.target.active?'O usuário perderá o acesso e suas sessões atuais serão encerradas. Nenhum registro será excluído.':'O usuário poderá entrar novamente utilizando sua senha atual.'}</p>}
    {field('current_password','Sua senha atual de administrador','password',{maxLength:300,autoComplete:'current-password'})}
    {error&&<div className="error" role="alert">{error}</div>}
    <div className="actions"><button type="submit" className="primary" disabled={saving}>{saving?'Salvando…':action.kind==='create'?'Cadastrar administrador':action.kind==='password'?'Salvar nova senha':action.target.active?'Confirmar bloqueio':'Reativar acesso'}</button><button className="secondary" type="button" disabled={saving} onClick={close}>Cancelar</button></div>
  </form></div>}
 </>;
}
