import React,{useEffect,useState} from 'react';
import {Plus,RefreshCw,LockKeyhole,ShieldCheck,UserRoundCheck,Settings2,UserRoundX,X} from 'lucide-react';

const modules=[['dashboard','Dashboard'],['simulator','Simulador'],['fleet','Frota'],['customers','Clientes e fiadores'],['contracts','Contratos'],['maintenance','Manutenção'],['finance','Financeiro']];
export default function AdminUsers({req,logout}){
 const [users,setUsers]=useState([]),[loading,setLoading]=useState(true),[listError,setListError]=useState(''),[notice,setNotice]=useState('');
 const [action,setAction]=useState(null),[form,setForm]=useState({}),[saving,setSaving]=useState(false),[error,setError]=useState('');
 async function load(){
  setLoading(true);setListError('');
  try{setUsers(await req('/admin/users'))}catch(e){setListError(e.message)}finally{setLoading(false)}
 }
 useEffect(()=>{let live=true;req('/admin/users').then(r=>{if(live){setUsers(r);setLoading(false)}}).catch(e=>{if(live){setListError(e.message);setLoading(false)}});return()=>{live=false}},[]);
 function open(kind,target=null){setError('');setNotice('');setForm({name:'',email:'',password:'',confirmation:'',current_password:'',role:target?.role||'staff',permissions:target?.role==='staff'?[...target.permissions]:[]});setAction({kind,target})}
 function close(){if(saving)return;setAction(null);setForm({});setError('')}
 const field=(name,label,type='text',options={})=><label key={name}>{label}<input name={name} type={type} value={form[name]||''} onChange={e=>setForm(f=>({...f,[name]:e.target.value}))} required {...options}/></label>;
 async function submit(e){
  e.preventDefault();if(saving)return;setError('');
  if(['create','password'].includes(action.kind)&&form.password!==form.confirmation){setError('As senhas não coincidem.');return}
  if(['create','permissions'].includes(action.kind)&&form.role==='staff'&&!form.permissions.length){setError('Selecione ao menos um módulo para o funcionário.');return}
  setSaving(true);
  try{
   if(action.kind==='create'){
    await req('/admin/users',{method:'POST',body:{name:form.name,email:form.email,password:form.password,current_password:form.current_password,role:form.role,permissions:form.role==='staff'?form.permissions:[]}});
    setNotice('Usuário cadastrado com sucesso.');
   }else if(action.kind==='permissions'){
    await req('/admin/users/'+action.target.id+'/permissions',{method:'PATCH',body:{role:form.role,permissions:form.role==='staff'?form.permissions:[],current_password:form.current_password}});
    setNotice('Perfil e permissões atualizados. O usuário deverá entrar novamente.');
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
 const title=action?.kind==='create'?'Novo usuário':action?.kind==='permissions'?'Editar perfil e permissões':action?.kind==='password'?'Redefinir senha':action?.target?.active?'Bloquear acesso':'Reativar acesso';
 const supported=users.length>0&&users.every(u=>Array.isArray(u.permissions));
 return <>
  {notice&&<div className="success" role="status">{notice}</div>}
  <section className="panel">
   <div className="section-title"><h2>Usuários do sistema</h2><div className="actions" style={{margin:0}}><button className="secondary" disabled={loading} onClick={load}><RefreshCw size={15}/> Atualizar lista</button><button className="primary" disabled={!supported} onClick={()=>open('create')}><Plus size={17}/> Novo usuário</button></div></div>
   <p>Administradores têm acesso completo. Funcionários acessam somente os módulos selecionados.</p>
   {!loading&&users.length>0&&!supported&&<div className="error">A versão do servidor ainda não oferece controle de permissões. Aguarde a atualização antes de cadastrar usuários.</div>}
   {listError&&<div className="error" role="alert">{listError}</div>}
   <div className="table-scroll"><table><thead><tr><th>Nome</th><th>E-mail de acesso</th><th>Perfil</th><th>Situação</th><th>Ações</th></tr></thead>
    <tbody>{users.map(u=><tr key={u.id}>
      <td><b>{u.name||(u.role==='admin'?'Administrador':'Funcionário')}</b>{u.is_current&&<small style={{display:'block',color:'var(--muted)',marginTop:4}}>Sua conta</small>}</td>
      <td>{u.email}</td><td><span className={"status "+(u.role==="admin"?"active":"reserved")}><ShieldCheck size={13} style={{marginRight:5}}/>{u.role==="admin"?"Administrador":"Funcionário"}</span>{u.role==="staff"&&<small style={{display:"block",marginTop:5,color:"var(--muted)",maxWidth:220,whiteSpace:"normal"}}>{modules.filter(([key])=>u.permissions?.includes(key)).map(([,label])=>label).join(", ")}</small>}</td>
      <td><span className={'status '+(u.active?'available':'overdue')}>{u.active?'Ativo':'Bloqueado'}</span></td>
      <td><div className="actions" style={{margin:0}}>
       {!u.is_current&&<button className="icon secondary" disabled={!supported} type="button" title="Editar perfil e permissões" aria-label={'Editar permissões de '+u.email} onClick={()=>open('permissions',u)}><Settings2 size={17}/></button>}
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

    </>}
    {['create','permissions'].includes(action.kind)&&<>
      <label>Perfil de acesso<select value={form.role} onChange={e=>setForm(f=>({...f,role:e.target.value}))}><option value="staff">Funcionário — acesso personalizado</option><option value="admin">Administrador — acesso total</option></select></label>
      {form.role==='staff'?<fieldset style={{border:'1px solid var(--line)',borderRadius:9,padding:12,margin:'0 0 14px'}}>
       <legend style={{fontSize:12,fontWeight:700,color:'var(--muted)'}}>Módulos autorizados</legend>
       {modules.map(([key,label])=><label key={key} style={{display:'flex',alignItems:'center',gap:10,margin:'8px 0',fontSize:13}}><input type="checkbox" style={{width:17,height:17,minHeight:0,padding:0,accentColor:'var(--accent)'}} checked={form.permissions.includes(key)} onChange={e=>setForm(f=>({...f,permissions:e.target.checked?[...f.permissions,key]:f.permissions.filter(x=>x!==key)}))}/>{label}</label>)}
       {form.permissions.includes('dashboard')&&<p style={{fontSize:11,margin:'8px 0 0'}}>O Dashboard inclui indicadores financeiros.</p>}
       {form.permissions.includes('contracts')&&!form.permissions.includes('finance')&&<p style={{fontSize:11,margin:'8px 0 0'}}>Contratos permite gerenciar cauções e consultar parcelas. Para registrar recebimentos de parcelas, libere Financeiro.</p>}
      </fieldset>:<p><ShieldCheck size={15} style={{verticalAlign:'middle'}}/> Acesso total, incluindo Configurações e Usuários.</p>}
      {action.kind==='permissions'&&<p>Quando as permissões forem alteradas, o usuário deverá entrar novamente.</p>}
    </>}
    {['create','password'].includes(action.kind)&&<>
      {field('password',action.kind==='create'?'Senha inicial':'Nova senha','password',{minLength:12,maxLength:300,autoComplete:'new-password',placeholder:'Mínimo de 12 caracteres'})}
      {field('confirmation','Confirme a senha','password',{minLength:12,maxLength:300,autoComplete:'new-password'})}
      {action.kind==='password'&&<p>As sessões anteriores desta conta serão encerradas. {action.target.is_current?'Você precisará entrar novamente.':''}</p>}
    </>}
    {action.kind==='status'&&<p>{action.target.active?'O usuário perderá o acesso e suas sessões atuais serão encerradas. Nenhum registro será excluído.':'O usuário poderá entrar novamente utilizando sua senha atual.'}</p>}
    {field('current_password','Sua senha atual de administrador','password',{maxLength:300,autoComplete:'current-password'})}
    {error&&<div className="error" role="alert">{error}</div>}
    <div className="actions"><button type="submit" className="primary" disabled={saving}>{saving?'Salvando…':action.kind==='create'?'Cadastrar usuário':action.kind==='permissions'?'Salvar permissões':action.kind==='password'?'Salvar nova senha':action.target.active?'Confirmar bloqueio':'Reativar acesso'}</button><button className="secondary" type="button" disabled={saving} onClick={close}>Cancelar</button></div>
  </form></div>}
 </>;
}
