import React,{useState} from 'react';
import {Plus,CalendarClock,Gauge,Pencil,X,CheckCircle2} from 'lucide-react';

const kinds=[['oil','Troca de óleo'],['oil_filter','Filtro de óleo'],['air_filter','Filtro de ar'],['review','Revisão geral'],['tires','Pneus'],['brakes','Freios'],['transmission','Relação / transmissão'],['spark_plug','Vela de ignição'],['other','Outros serviços']];
const typeLabel=Object.fromEntries(kinds);
const states={overdue:['Vencida','overdue'],due:['No limite','overdue'],soon:['Próxima','partial'],ok:['Em dia','available'],inactive:['Inativa','inactive'],transferred:['Moto transferida','inactive']};
const today=()=>{const p=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(x=>[x.type,x.value]));return p.year+'-'+p.month+'-'+p.day};
const brDate=v=>v?String(v).slice(0,10).split('-').reverse().join('/'):'—';
const money=v=>(Number(v||0)/100).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
const km=v=>v==null?'—':Number(v).toLocaleString('pt-BR')+' km';
const numberOrNull=v=>v===''||v==null?null:Number(v);
const nextFields=f=>({due_on:f.due_on||null,due_km:numberOrNull(f.due_km),interval_days:numberOrNull(f.interval_days),interval_km:numberOrNull(f.interval_km)});
const emptySchedule={due_on:'',due_km:'',interval_days:'',interval_km:''};
const formatMoto=m=>m?m.brand+' '+m.model+' · '+m.plate:'Moto';
const statusBadge=p=>{const [label,cls]=states[p.state]||['—','inactive'];return <span className={'status '+cls}>{label}</span>};

export default function MaintenanceManager({data,motos,req,onRefresh}){
 const [filter,setFilter]=useState('all'),[statusFilter,setStatusFilter]=useState('active'),[modal,setModal]=useState(null),[form,setForm]=useState({}),[saving,setSaving]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const plans=data?.plans||[],records=data?.records||[],legacy=data?.legacy_open||[],counts=data?.counts||{};
 const motoById=id=>motos.find(m=>m.id===id);
 const motoName=id=>formatMoto(motoById(id));
 const activeMotos=motos.filter(m=>m.status!=='transferred');
 const defaultMoto=filter!=='all'&&activeMotos.some(m=>m.id===filter)?filter:activeMotos[0]?.id||'';
 const matchingPlan=(id,kind)=>plans.find(p=>p.moto_id===id&&p.kind===kind&&p.active&&p.state!=='transferred');
 function scheduleDefaults(id,kind){
  const p=matchingPlan(id,kind);
  return {...emptySchedule,schedule_action:p?(p.interval_days||p.interval_km?'schedule':'finish'):'ignore',interval_days:p?.interval_days??'',interval_km:p?.interval_km??''};
 }
 function show(kind,target=null){
  const id=target?.moto_id||defaultMoto;
  setError('');setNotice('');setModal({kind,target});
  if(kind==='record'){
   const service=target?.kind||'oil';
   setForm({moto_id:id,kind:service,performed_on:today(),km:motoById(id)?.km??0,cost:'',description:'',workshop:'',...scheduleDefaults(id,service)});
  }else if(kind==='plan'){
   setForm({moto_id:id,kind:target?.kind||'oil',active:target?.active??true,due_on:target?.due_on||'',due_km:target?.due_km??'',interval_days:target?.interval_days??'',interval_km:target?.interval_km??''});
  }else if(kind==='odometer'){
   setForm({moto_id:id,km:motoById(id)?.km??0});
  }else{
   setForm({moto_id:id,kind:target.kind||'other',performed_on:target.performed_on||today(),km:kind==='legacy'?Math.max(target.km,motoById(id)?.km||0):target.km,cost:target.cost_cents/100,description:target.description||'',workshop:target.workshop||''});
  }
 }
 function close(){if(saving)return;setModal(null);setForm({});setError('')}
 function update(key,value){
  setForm(f=>{
   const n={...f,[key]:value};
   if((modal.kind==='record'||modal.kind==='odometer')&&key==='moto_id')n.km=motoById(value)?.km??0;
   if(modal.kind==='record'&&(key==='moto_id'||key==='kind'))Object.assign(n,scheduleDefaults(n.moto_id,n.kind));
   return n;
  });
 }
 async function submit(e){
  e.preventDefault();if(saving)return;setError('');setSaving(true);
  try{
   const f=form,m=modal;
   if(m.kind==='plan'){
    const body=nextFields(f);
    if(f.active&&!body.due_on&&body.due_km==null)throw Error('Informe pelo menos uma data ou quilometragem para o próximo serviço.');
    await req('/maintenance/plans'+(m.target?'/'+m.target.id:''),{method:m.target?'PATCH':'POST',body:m.target?{...body,active:f.active}:{...body,moto_id:f.moto_id,kind:f.kind}});
   }else if(m.kind==='odometer'){
    await req('/maintenance/motos/'+f.moto_id+'/odometer',{method:'PATCH',body:{km:Number(f.km)}});
   }else if(m.kind==='legacy'){
    await req('/maintenance/'+m.target.id+'/close',{method:'POST',body:{km:Number(f.km),cost_cents:Math.round(Number(f.cost||0)*100)}});
   }else{
    const body={performed_on:f.performed_on,km:Number(f.km),cost_cents:Math.round(Number(f.cost||0)*100),description:f.description,workshop:f.workshop};
    if(m.kind==='correct'){
     await req('/maintenance/records/'+m.target.id,{method:'PATCH',body});
    }else{
     await req('/maintenance/records',{method:'POST',body:{...body,moto_id:f.moto_id,kind:f.kind,schedule_action:f.schedule_action,next_due_on:f.due_on||null,next_due_km:numberOrNull(f.due_km),interval_days:numberOrNull(f.interval_days),interval_km:numberOrNull(f.interval_km)}});
    }
   }
   setModal(null);setForm({});setNotice('Registro atualizado com sucesso.');
   try{await onRefresh()}catch(err){setNotice('Operação salva. Atualize os dados para consultar o resultado.');setError(err.message)}
  }catch(err){setError(err.message)}finally{setSaving(false)}
 }
 const input=(key,label,type='text',opts={})=><label>{label}<input type={type} value={form[key]??''} onChange={e=>update(key,e.target.value)} {...opts}/></label>;
 const motoSelect=(disabled=false,includeTransferred=false)=><label>Moto<select required value={form.moto_id||''} disabled={disabled} onChange={e=>update('moto_id',e.target.value)}><option value="">Selecione a moto</option>{(includeTransferred?motos:activeMotos).map(m=><option key={m.id} value={m.id}>{formatMoto(m)}</option>)}</select></label>;
 const kindSelect=(disabled=false)=><label>Tipo de manutenção<select value={form.kind||'oil'} disabled={disabled} onChange={e=>update('kind',e.target.value)}>{kinds.map(([k,v])=><option value={k} key={k}>{v}</option>)}</select></label>;
 const scheduleInputs=<div className="form-grid">{input('due_on','Próxima data','date')}{input('due_km','Próxima quilometragem (km)','number',{min:0,max:10000000,step:1})}{input('interval_days','Repetir a cada quantos dias (opcional)','number',{min:1,max:3650,step:1})}{input('interval_km','Repetir a cada quantos km (opcional)','number',{min:1,max:1000000,step:1})}</div>;
 const visiblePlans=plans.filter(p=>(filter==='all'||p.moto_id===filter)&&(statusFilter==='all'||(statusFilter==='active'?['overdue','due','soon','ok'].includes(p.state):statusFilter==='urgent'?['overdue','due'].includes(p.state):p.state===statusFilter)));
 const visibleRecords=records.filter(r=>filter==='all'||r.moto_id===filter);
 const titles={record:'Registrar serviço realizado',correct:'Corrigir registro de manutenção',plan:modal?.target?'Editar programação':'Programar manutenção',odometer:'Atualizar quilometragem',legacy:'Concluir registro anterior'};
 return <>
  {notice&&<div className="success" role="status">{notice}</div>}{!modal&&error&&<div className="error" role="alert">{error}</div>}
  <div className="stats">
   <button className="stat" onClick={()=>setStatusFilter('urgent')}><small>Vencidas / no limite</small><strong style={{color:'#b42332'}}>{counts.overdue||0}</strong></button>
   <button className="stat" onClick={()=>setStatusFilter('soon')}><small>Próximas manutenções</small><strong style={{color:'#946200'}}>{counts.soon||0}</strong></button>
   <button className="stat" onClick={()=>setStatusFilter('ok')}><small>Controles em dia</small><strong style={{color:'#087044'}}>{counts.ok||0}</strong></button>
   <div className="stat"><small>Total de serviços registrados</small><strong>{money(data?.total_cost_cents)}</strong></div>
  </div>
  <section className="panel">
   <div className="section-title" style={{flexWrap:'wrap'}}><h2>Agenda preventiva</h2><div className="actions" style={{margin:0}}><button className="secondary" disabled={!activeMotos.length} onClick={()=>show('odometer')}><Gauge size={16}/> Atualizar KM</button><button className="secondary" disabled={!activeMotos.length} onClick={()=>show('plan')}><CalendarClock size={16}/> Programar manutenção</button><button className="primary" disabled={!motos.length} onClick={()=>show('record')}><Plus size={17}/> Registrar serviço</button></div></div>
   <p>Os lembretes consideram a data e/ou o KM cadastrados. Próxima: faltam até 7 dias ou 500 km. Ao atingir qualquer limite, o controle exige atenção.</p>
   <div className="form-grid"><label>Filtrar por moto<select value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">Todas as motos</option>{motos.map(m=><option key={m.id} value={m.id}>{formatMoto(m)}</option>)}</select></label><label>Situação<select value={statusFilter} onChange={e=>setStatusFilter(e.target.value)}><option value="active">Programações ativas</option><option value="urgent">Vencidas / no limite</option><option value="soon">Próximas</option><option value="ok">Em dia</option><option value="inactive">Inativas</option><option value="all">Todas</option></select></label></div>
   <div className="table-scroll"><table><thead><tr><th>Moto</th><th>Manutenção</th><th>KM atual</th><th>Próxima data</th><th>Próximo KM</th><th>Situação</th><th>Ações</th></tr></thead><tbody>
    {visiblePlans.map(p=><tr key={p.id}><td><b>{motoName(p.moto_id)}</b></td><td><b>{typeLabel[p.kind]}</b>{p.last_service_on&&<small style={{display:'block',marginTop:4,color:'var(--muted)'}}>Última: {brDate(p.last_service_on)} · {km(p.last_service_km)}</small>}</td><td>{km(p.current_km)}</td><td>{brDate(p.due_on)}</td><td>{km(p.due_km)}</td><td>{statusBadge(p)}</td><td><div className="actions" style={{margin:0}}><button className="icon secondary" title="Editar programação" aria-label="Editar programação" onClick={()=>show('plan',p)}><Pencil size={16}/></button>{p.active&&p.state!=='transferred'&&<button className="secondary" onClick={()=>show('record',p)}><CheckCircle2 size={15}/> Registrar</button>}</div></td></tr>)}
    {visiblePlans.length===0&&<tr><td className="empty" colSpan={7}>Nenhuma programação nesta visão.</td></tr>}
   </tbody></table></div>
  </section>
  {legacy.length>0&&<section className="panel"><h2>Registros anteriores pendentes</h2><p>Conclua os registros que já existiam na versão anterior. Novas manutenções são registradas diretamente como realizadas.</p><div className="table-scroll"><table><thead><tr><th>Moto</th><th>Serviço</th><th>Abertura</th><th>Ação</th></tr></thead><tbody>{legacy.map(r=><tr key={r.id}><td>{motoName(r.moto_id)}</td><td>{r.description}</td><td>{brDate(r.opened_at)}</td><td><button className="secondary" onClick={()=>show('legacy',r)}>Concluir registro</button></td></tr>)}</tbody></table></div></section>}
  <section className="panel"><div className="section-title"><h2>Histórico de manutenções realizadas</h2><small style={{color:'var(--muted)'}}>{visibleRecords.length} registros</small></div><div className="table-scroll"><table><thead><tr><th>Data</th><th>Moto</th><th>Serviço</th><th>Oficina / fornecedor</th><th>KM do serviço</th><th>Valor</th><th>Ações</th></tr></thead><tbody>{visibleRecords.map(r=><tr key={r.id}><td>{brDate(r.performed_on)}</td><td><b>{motoName(r.moto_id)}</b></td><td><b>{r.legacy?r.description:typeLabel[r.kind]}</b>{!r.legacy&&r.description!==typeLabel[r.kind]&&<small style={{display:'block',maxWidth:230,whiteSpace:'normal',marginTop:4,color:'var(--muted)'}}>{r.description}</small>}</td><td>{r.workshop||'—'}</td><td>{km(r.km)}</td><td>{money(r.cost_cents)}</td><td>{!r.legacy?<button className="icon secondary" title="Corrigir registro" aria-label="Corrigir registro" onClick={()=>show('correct',r)}><Pencil size={16}/></button>:<small>Registro anterior</small>}</td></tr>)}{!visibleRecords.length&&<tr><td className="empty" colSpan={7}>Nenhuma manutenção registrada.</td></tr>}</tbody></table></div></section>
  {modal&&<div className="overlay"><form className="panel modal" style={{width:'min(100%,650px)'}} role="dialog" aria-modal="true" aria-labelledby="hc-maintenance-title" onSubmit={submit}>
   <div className="section-title"><h2 id="hc-maintenance-title">{titles[modal.kind]}</h2><button type="button" className="icon secondary" title="Fechar" aria-label="Fechar" disabled={saving} onClick={close}><X size={17}/></button></div>
   {modal.kind==='plan'?<>
    <div className="form-grid">{motoSelect(!!modal.target)}{kindSelect(!!modal.target)}</div>{scheduleInputs}
    <p>Defina os limites conforme a sua programação de manutenção. Os intervalos são opcionais e serão usados para calcular o próximo vencimento ao registrar um serviço.</p>
    {modal.target&&<label style={{display:'flex',alignItems:'center',gap:10}}><input type="checkbox" checked={form.active} onChange={e=>update('active',e.target.checked)} style={{width:17,height:17,minHeight:0}}/> Programação ativa</label>}
   </>:modal.kind==='odometer'?<>
    {motoSelect()}<p>Última quilometragem: <b>{km(motoById(form.moto_id)?.km)}</b></p>{input('km','Quilometragem atual (km)','number',{required:true,min:motoById(form.moto_id)?.km??0,max:10000000,step:1})}
   </>:modal.kind==='legacy'?<>
    <p>{motoName(form.moto_id)} · {modal.target.description}</p>{input('km','Quilometragem atual','number',{required:true,min:motoById(form.moto_id)?.km??0,step:1})}{input('cost','Valor final (R$)','number',{required:true,min:0,max:1000000,step:.01})}
   </>:<>
    <div className="form-grid">{motoSelect(modal.kind==='correct',true)}{kindSelect(modal.kind==='correct')}{input('performed_on','Data do serviço','date',{required:true,max:today()})}{input('km','KM na data do serviço','number',{required:true,min:0,max:10000000,step:1})}{input('workshop','Oficina / fornecedor','text',{maxLength:160})}{input('cost','Valor pago (R$)','number',{min:0,max:1000000,step:.01})}</div>
    <label>Descrição / observações<textarea rows={3} value={form.description||''} onChange={e=>update('description',e.target.value)} maxLength={1000} style={{width:'100%',font:'inherit',border:'1px solid var(--line)',borderRadius:8,padding:10}}/></label>
    {modal.kind==='record'&&<><label>Programação preventiva<select value={form.schedule_action||'ignore'} onChange={e=>update('schedule_action',e.target.value)}><option value="ignore">Somente registrar histórico</option>{motoById(form.moto_id)?.status!=='transferred'&&<option value="schedule">Definir / atualizar próxima manutenção</option>}{matchingPlan(form.moto_id,form.kind)&&<option value="finish">Concluir programação sem próxima manutenção</option>}</select></label>{form.schedule_action==='schedule'&&<>{scheduleInputs}<p>Com um intervalo preenchido, o próximo limite será calculado a partir da data e do KM informados, caso não seja definido manualmente.</p></>}</>}
    {modal.kind==='correct'&&<p>Se modificar a data ou o KM, confira também a programação preventiva. A quilometragem atual da moto não é reduzida automaticamente.</p>}
   </>}
   {error&&<div className="error" role="alert">{error}</div>}
   <div className="actions"><button className="primary" type="submit" disabled={saving}>{saving?'Salvando…':modal.kind==='record'?'Registrar manutenção':'Salvar'}</button><button className="secondary" type="button" disabled={saving} onClick={close}>Cancelar</button></div>
  </form></div>}
 </>;
}
