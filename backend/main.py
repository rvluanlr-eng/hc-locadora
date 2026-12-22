"""HC Locadora — primeira etapa independente do CANOG."""
from __future__ import annotations
import os, re, calendar, uuid, hashlib, hmac, secrets, time
from collections import defaultdict, deque
from threading import Lock
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from contextlib import asynccontextmanager
from zoneinfo import ZoneInfo
import jwt
from fastapi import FastAPI, Depends, HTTPException, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, String, Integer, Text, Date, DateTime, ForeignKey, select, func, Boolean, UniqueConstraint, inspect, JSON
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session, sessionmaker
from sqlalchemy.exc import IntegrityError
from fastapi.responses import JSONResponse

DB_URL=os.getenv('DATABASE_URL','sqlite:///./hc_locadora_dev.db')
if DB_URL.startswith('postgres://'):DB_URL='postgresql+psycopg://'+DB_URL[11:]
elif DB_URL.startswith('postgresql://'):DB_URL='postgresql+psycopg://'+DB_URL[13:]
SECRET=os.getenv('JWT_SECRET','')
PRODUCTION=os.getenv('APP_ENV','development').lower()=='production'
ORIGINS=[v.strip() for v in os.getenv('CORS_ORIGINS','http://localhost:5173,http://127.0.0.1:5173').split(',') if v.strip()]
engine=create_engine(DB_URL,connect_args={'check_same_thread':False} if DB_URL.startswith('sqlite') else {},pool_pre_ping=True)
SessionLocal=sessionmaker(bind=engine,expire_on_commit=False)
TZ=ZoneInfo('America/Sao_Paulo')
def today():return datetime.now(TZ).date()
def now():return datetime.now(timezone.utc)
def uid():return str(uuid.uuid4())
def fail(code,message):raise HTTPException(code,message)
class Base(DeclarativeBase):pass
class Admin(Base):
 __tablename__='hc_admin'
 id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
 email:Mapped[str]=mapped_column(String(254),unique=True)
 password_hash:Mapped[str]=mapped_column(String(250))
# Separate table: existing administrator rows remain unchanged.
class AdminAccess(Base):
 __tablename__='hc_admin_access'
 admin_id:Mapped[str]=mapped_column(ForeignKey('hc_admin.id'),primary_key=True)
 name:Mapped[str]=mapped_column(String(160),default='')
 active:Mapped[bool]=mapped_column(Boolean,default=True)
 session_version:Mapped[int]=mapped_column(Integer,default=0)
# Existing users without a role row retain administrator access.
class UserRole(Base):
 __tablename__='hc_user_roles'
 admin_id:Mapped[str]=mapped_column(ForeignKey('hc_admin.id'),primary_key=True)
 role:Mapped[str]=mapped_column(String(20))
 permissions:Mapped[list[str]]=mapped_column(JSON,default=list)
class Moto(Base):
 __tablename__='hc_motos'
 id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
 plate:Mapped[str]=mapped_column(String(7),unique=True)
 brand:Mapped[str]=mapped_column(String(80))
 model:Mapped[str]=mapped_column(String(120))
 year:Mapped[int]=mapped_column(Integer)
 color:Mapped[str]=mapped_column(String(60),default='')
 renavam:Mapped[str|None]=mapped_column(String(11),unique=True,nullable=True)
 chassis:Mapped[str|None]=mapped_column(String(17),unique=True,nullable=True)
 km:Mapped[int]=mapped_column(Integer,default=0)
 cost_cents:Mapped[int]=mapped_column(Integer,default=0)
 status:Mapped[str]=mapped_column(String(20),default='available')
 notes:Mapped[str]=mapped_column(Text,default='')
class Customer(Base):
 __tablename__='hc_customers'
 id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
 name:Mapped[str]=mapped_column(String(160))
 cpf:Mapped[str]=mapped_column(String(11),unique=True)
 phone:Mapped[str]=mapped_column(String(30),default='')
 email:Mapped[str]=mapped_column(String(254),default='')
 address:Mapped[str]=mapped_column(String(400),default='')
 cnh:Mapped[str]=mapped_column(String(40),default='')
 cnh_expiry:Mapped[date|None]=mapped_column(Date,nullable=True)
 role:Mapped[str]=mapped_column(String(20),default='client')
class Contract(Base):
 __tablename__='hc_contracts'
 id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
 moto_id:Mapped[str]=mapped_column(ForeignKey('hc_motos.id'),index=True)
 customer_id:Mapped[str]=mapped_column(ForeignKey('hc_customers.id'),index=True)
 guarantor_id:Mapped[str|None]=mapped_column(ForeignKey('hc_customers.id'),nullable=True)
 status:Mapped[str]=mapped_column(String(20),default='draft',index=True)
 period:Mapped[str]=mapped_column(String(20))
 count:Mapped[int]=mapped_column(Integer)
 installment_cents:Mapped[int]=mapped_column(Integer)
 first_due:Mapped[date]=mapped_column(Date)
 deposit_cents:Mapped[int]=mapped_column(Integer)
 deposit_mode:Mapped[str]=mapped_column(String(20))
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
 activated_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
 closed_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
 note:Mapped[str]=mapped_column(Text,default='')
class Installment(Base):
 __tablename__='hc_installments'
 __table_args__=(UniqueConstraint('contract_id','number'),)
 id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
 contract_id:Mapped[str]=mapped_column(ForeignKey('hc_contracts.id'),index=True)
 number:Mapped[int]=mapped_column(Integer)
 due:Mapped[date]=mapped_column(Date,index=True)
 amount_cents:Mapped[int]=mapped_column(Integer)
class Payment(Base):
 __tablename__='hc_payments'
 id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
 installment_id:Mapped[str]=mapped_column(ForeignKey('hc_installments.id'),index=True)
 amount_cents:Mapped[int]=mapped_column(Integer)
 method:Mapped[str]=mapped_column(String(20))
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
 reference:Mapped[str]=mapped_column(String(160),default='')
class DepositMovement(Base):
 __tablename__='hc_deposit_movements'
 id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
 contract_id:Mapped[str]=mapped_column(ForeignKey('hc_contracts.id'),index=True)
 kind:Mapped[str]=mapped_column(String(20))
 amount_cents:Mapped[int]=mapped_column(Integer)
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
 reference:Mapped[str]=mapped_column(String(160),default='')
class Maintenance(Base):
 __tablename__='hc_maintenance'
 id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
 moto_id:Mapped[str]=mapped_column(ForeignKey('hc_motos.id'),index=True)
 description:Mapped[str]=mapped_column(Text)
 km:Mapped[int]=mapped_column(Integer)
 cost_cents:Mapped[int]=mapped_column(Integer,default=0)
 status:Mapped[str]=mapped_column(String(20),default='open')
 opened_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
 closed_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
# Additional tables preserve earlier maintenance history and fleet records.
class MaintenanceDetail(Base):
 __tablename__='hc_maintenance_details'
 maintenance_id:Mapped[str]=mapped_column(ForeignKey('hc_maintenance.id'),primary_key=True)
 kind:Mapped[str]=mapped_column(String(30))
 performed_on:Mapped[date]=mapped_column(Date)
 workshop:Mapped[str]=mapped_column(String(160),default='')
class MaintenancePlan(Base):
 __tablename__='hc_maintenance_plans'
 __table_args__=(UniqueConstraint('moto_id','kind'),)
 id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
 moto_id:Mapped[str]=mapped_column(ForeignKey('hc_motos.id'),index=True)
 kind:Mapped[str]=mapped_column(String(30))
 due_on:Mapped[date|None]=mapped_column(Date,nullable=True)
 due_km:Mapped[int|None]=mapped_column(Integer,nullable=True)
 interval_days:Mapped[int|None]=mapped_column(Integer,nullable=True)
 interval_km:Mapped[int|None]=mapped_column(Integer,nullable=True)
 active:Mapped[bool]=mapped_column(Boolean,default=True)
 last_record_id:Mapped[str|None]=mapped_column(ForeignKey('hc_maintenance.id'),nullable=True)
class Audit(Base):
 __tablename__='hc_audit'
 id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
 actor_id:Mapped[str]=mapped_column(String(36))
 action:Mapped[str]=mapped_column(String(50))
 target:Mapped[str]=mapped_column(String(36))
 at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
def audit(s,u,action,target):s.add(Audit(actor_id=u.id,action=action,target=target))
def pw_hash(p):
 salt=secrets.token_hex(16);return salt+':'+hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),310000).hex()
def pw_verify(p,h):
 try:
  salt,d=h.split(':');return hmac.compare_digest(d,hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),310000).hex())
 except ValueError:return False

@asynccontextmanager
async def lifespan(app):
 if len(SECRET)<32:raise RuntimeError('Configure JWT_SECRET com pelo menos 32 caracteres.')
 if PRODUCTION and (not DB_URL.startswith('postgresql') or '*' in ORIGINS or not ORIGINS):raise RuntimeError('Produção exige PostgreSQL exclusivo e CORS explícito.')
 if {'devices','tenants','contracts'}.issubset(set(inspect(engine).get_table_names())):raise RuntimeError('Banco CANOG detectado: crie um banco exclusivo para HC Locadora.')
 Base.metadata.create_all(engine)
 with SessionLocal() as s:
  if not s.scalar(select(Admin.id).limit(1)):
   email=os.getenv('ADMIN_EMAIL','').strip().lower();pw=os.getenv('ADMIN_PASSWORD','')
   if not email or '@' not in email or len(pw)<12:raise RuntimeError('Configure ADMIN_EMAIL e ADMIN_PASSWORD (mínimo 12 caracteres).')
   s.add(Admin(email=email,password_hash=pw_hash(pw)));s.commit()
 yield

app=FastAPI(title='HC Locadora API',version='0.1.0',lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=ORIGINS,allow_methods=['GET','POST','PATCH'],allow_headers=['Authorization','Content-Type'])
@app.exception_handler(IntegrityError)
async def conflict(request:Request,exc:IntegrityError):return JSONResponse(status_code=409,content={'detail':'Registro duplicado ou conflito de cadastro.'})
def db():
 with SessionLocal() as s:yield s
def admin_access(s,u):
 return s.get(AdminAccess,u.id,populate_existing=True)
def admin_active(s,u):
 a=admin_access(s,u)
 return a is None or a.active
PERMISSIONS=('dashboard','simulator','fleet','customers','contracts','maintenance','finance')
Permission=Literal['dashboard','simulator','fleet','customers','contracts','maintenance','finance']
def role_info(s,u):
 r=s.get(UserRole,u.id,populate_existing=True)
 if r is None or r.role=='admin':return 'admin',list(PERMISSIONS)
 return 'staff',[p for p in PERMISSIONS if p in (r.permissions or [])]
def allowed(s,u,*permissions):
 role,granted=role_info(s,u)
 return role=='admin' or bool(set(permissions)&set(granted))
def admin_view(s,u,current_id):
 a=admin_access(s,u);role,permissions=role_info(s,u)
 return {'id':u.id,'name':a.name if a else '', 'email':u.email,'role':role,'permissions':permissions,'active':a.active if a else True,'is_current':u.id==current_id}
def actor(authorization:str|None=Header(None),s:Session=Depends(db)):
 if not authorization or not authorization.startswith('Bearer '):fail(401,'Sessão ausente.')
 try:
  data=jwt.decode(authorization[7:],SECRET,algorithms=['HS256'],audience='hc-locadora',options={'require':['exp','sub','aud']})
  u=s.get(Admin,data['sub'])
  if not u:fail(401,'Sessão inválida.')
  access=admin_access(s,u)
  if (access and not access.active) or data.get('ver',0)!=(access.session_version if access else 0):fail(401,'Sessão inválida ou encerrada. Entre novamente.')
  return u
 except jwt.PyJWTError:fail(401,'Sessão expirada ou inválida.')
def requires(*permissions):
 def check(u:Admin=Depends(actor),s:Session=Depends(db)):
  if not allowed(s,u,*permissions):fail(403,'Você não tem permissão para acessar este módulo.')
  return u
 return check
admin_only=requires()
class Login(BaseModel):
 email:str=Field(max_length=254);password:str=Field(max_length=300)
@app.get('/health')
def health():return {'status':'ok','system':'HC Locadora'}
# Limite local de tentativas. Em várias réplicas, adicionar controle compartilhado.
_attempts=defaultdict(deque);_attempt_lock=Lock()
@app.post('/auth/login')
def login(b:Login,request:Request,s:Session=Depends(db)):
 key=request.client.host if request.client else 'local';t=time.monotonic()
 with _attempt_lock:
  for old in list(_attempts):
   if not _attempts[old] or t-_attempts[old][-1]>600:del _attempts[old]
  if key not in _attempts and len(_attempts)>=2048:fail(429,'Muitas tentativas. Tente novamente em alguns minutos.')
  q=_attempts[key]
  while q and t-q[0]>600:q.popleft()
  if len(q)>=10:fail(429,'Muitas tentativas. Aguarde antes de tentar novamente.')
  q.append(t)
 u=s.scalar(select(Admin).where(Admin.email==b.email.strip().lower()).with_for_update())
 if not u or not pw_verify(b.password,u.password_hash):fail(401,'E-mail ou senha incorretos.')
 access=admin_access(s,u)
 if access and not access.active:fail(401,'E-mail ou senha incorretos.')
 with _attempt_lock:_attempts.pop(key,None)
 return {'access_token':jwt.encode({'sub':u.id,'aud':'hc-locadora','ver':access.session_version if access else 0,'exp':now()+timedelta(hours=8)},SECRET,algorithm='HS256')}
@app.get('/auth/me')
def me(u:Admin=Depends(actor),s:Session=Depends(db)):
 return admin_view(s,u,u.id)

# User management is available to authenticated administrators only.
# Mutating operations require the current administrator's own password.
class RoleFields(BaseModel):
 role:Literal['admin','staff']='admin'
 permissions:list[Permission]=Field(default_factory=list,max_length=len(PERMISSIONS))
def normalized_permissions(b):
 if b.role=='admin':return list(PERMISSIONS)
 selected=[p for p in PERMISSIONS if p in b.permissions]
 if not selected:fail(422,'Selecione ao menos um módulo para o funcionário.')
 return selected
class NewAdmin(RoleFields):
 name:str=Field(min_length=2,max_length=160)
 email:str=Field(min_length=3,max_length=254)
 password:str=Field(min_length=12,max_length=300)
 current_password:str=Field(min_length=1,max_length=300)
class AdminPassword(BaseModel):
 password:str=Field(min_length=12,max_length=300)
 current_password:str=Field(min_length=1,max_length=300)
class AdminStatus(BaseModel):
 active:bool
 current_password:str=Field(min_length=1,max_length=300)
class AdminRoleEdit(RoleFields):
 role:Literal['admin','staff']
 current_password:str=Field(min_length=1,max_length=300)
def admin_change_authorized(s,u,password):
 # Serialize account management changes, including mutual blocking attempts.
 rows=s.scalars(select(Admin).order_by(Admin.id).with_for_update().execution_options(populate_existing=True)).all()
 accounts={a.id:a for a in rows}
 current=accounts.get(u.id)
 if not current or not admin_active(s,current):fail(401,'Sua sessão foi encerrada.')
 if not allowed(s,current):fail(403,'Somente administradores podem gerenciar usuários.')
 if not pw_verify(password,current.password_hash):fail(403,'Sua senha atual está incorreta.')
 return accounts
def ensure_admin_access(s,u):
 a=admin_access(s,u)
 if a is None:
  a=AdminAccess(admin_id=u.id,name='',active=True,session_version=0);s.add(a)
 return a
@app.get('/admin/users')
def list_admins(u:Admin=Depends(admin_only),s:Session=Depends(db)):
 return [admin_view(s,a,u.id) for a in s.scalars(select(Admin).order_by(Admin.email)).all()]
@app.post('/admin/users',status_code=201)
def create_admin(b:NewAdmin,u:Admin=Depends(admin_only),s:Session=Depends(db)):
 admin_change_authorized(s,u,b.current_password)
 name=b.name.strip();email=b.email.strip().lower()
 if len(name)<2:fail(422,'Informe o nome do usuário.')
 permissions=normalized_permissions(b)
 if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):fail(422,'Informe um e-mail válido.')
 if s.scalar(select(Admin.id).where(Admin.email==email)):fail(409,'Já existe um usuário com este e-mail.')
 a=Admin(email=email,password_hash=pw_hash(b.password));s.add(a);s.flush()
 s.add(AdminAccess(admin_id=a.id,name=name,active=True,session_version=0))
 s.add(UserRole(admin_id=a.id,role=b.role,permissions=permissions))
 audit(s,u,'admin.created',a.id);s.commit()
 return admin_view(s,a,u.id)
@app.post('/admin/users/{id}/password')
def reset_admin_password(id:str,b:AdminPassword,u:Admin=Depends(admin_only),s:Session=Depends(db)):
 accounts=admin_change_authorized(s,u,b.current_password)
 a=accounts.get(id)
 if not a:fail(404,'Usuário não encontrado.')
 access=ensure_admin_access(s,a)
 a.password_hash=pw_hash(b.password);access.session_version+=1
 audit(s,u,'admin.password_reset',id);s.commit()
 return {'status':'ok','current_session_revoked':id==u.id}
@app.patch('/admin/users/{id}/status')
def set_admin_status(id:str,b:AdminStatus,u:Admin=Depends(admin_only),s:Session=Depends(db)):
 accounts=admin_change_authorized(s,u,b.current_password)
 a=accounts.get(id)
 if not a:fail(404,'Usuário não encontrado.')
 if id==u.id and not b.active:fail(409,'Não é possível bloquear seu próprio acesso.')
 access=ensure_admin_access(s,a)
 if access.active!=b.active:
  access.active=b.active;access.session_version+=1
  audit(s,u,'admin.enabled' if b.active else 'admin.disabled',id)
 s.commit()
 return admin_view(s,a,u.id)
@app.patch('/admin/users/{id}/permissions')
def set_user_role(id:str,b:AdminRoleEdit,u:Admin=Depends(admin_only),s:Session=Depends(db)):
 accounts=admin_change_authorized(s,u,b.current_password)
 a=accounts.get(id)
 if not a:fail(404,'Usuário não encontrado.')
 if id==u.id and b.role!='admin':fail(409,'Você não pode remover seu próprio perfil de administrador.')
 permissions=normalized_permissions(b)
 old_role,old_permissions=role_info(s,a)
 if old_role!=b.role or old_permissions!=permissions:
  r=s.get(UserRole,a.id,populate_existing=True)
  if r is None:s.add(UserRole(admin_id=a.id,role=b.role,permissions=permissions))
  else:r.role=b.role;r.permissions=permissions
  access=ensure_admin_access(s,a);access.session_version+=1
  audit(s,u,'admin.permissions_updated',a.id);s.commit()
 return admin_view(s,a,u.id)
def get(s,cls,id,lock=False):
 q=select(cls).where(cls.id==id)
 if lock:q=q.with_for_update()
 v=s.scalar(q)
 if not v:fail(404,'Registro não encontrado.')
 return v
def dump(v):return {c.name:getattr(v,c.name) for c in v.__table__.columns}
def links(s,moto_id,exclude=None):
 q=select(Contract).where(Contract.moto_id==moto_id,Contract.status.in_(['draft','active']))
 if exclude:q=q.where(Contract.id!=exclude)
 return s.scalars(q).all()
def open_os(s,moto_id):
 return bool(s.scalar(select(Maintenance.id).where(Maintenance.moto_id==moto_id,Maintenance.status=='open').limit(1)))
def effective(s,m):
 if open_os(s,m.id):return 'maintenance'
 cs=links(s,m.id)
 if any(c.status=='active' for c in cs):return 'rented'
 if cs:return 'reserved'
 return m.status
MANUAL=('available','maintenance','inactive','sinistrada')
class MotoData(BaseModel):
 plate:str=Field(min_length=7,max_length=9)
 brand:str=Field(min_length=1,max_length=80);model:str=Field(min_length=1,max_length=120)
 year:int=Field(ge=1900,le=2100);color:str=Field(default='',max_length=60)
 renavam:str|None=Field(default=None,max_length=20);chassis:str|None=Field(default=None,max_length=30)
 km:int=Field(default=0,ge=0);cost_cents:int=Field(default=0,ge=0,le=100000000)
 status:Literal['available','maintenance','inactive','sinistrada']='available'
 notes:str=Field(default='',max_length=1000)
def moto_values(b):
 val=b.model_dump();val['plate']=re.sub(r'[^A-Z0-9]','',val['plate'].upper())
 if not re.fullmatch(r'[A-Z]{3}[0-9][A-Z0-9][0-9]{2}',val['plate']):fail(422,'Informe uma placa válida (7 caracteres).')
 val['renavam']=re.sub(r'\D','',val['renavam'] or '') or None
 val['chassis']=re.sub(r'\s','',val['chassis'] or '').upper() or None
 if val['renavam'] and len(val['renavam'])!=11:fail(422,'Renavam deve ter 11 dígitos.')
 if val['chassis'] and not re.fullmatch(r'[A-Z0-9]{17}',val['chassis']):fail(422,'Chassi deve ter 17 caracteres.')
 return val
@app.get('/motos')
def motos(u:Admin=Depends(requires('fleet')),s:Session=Depends(db)):
 return [{**dump(m),'base_status':m.status,'status':effective(s,m),'can_change_status':not links(s,m.id) and not open_os(s,m.id) and m.status!='transferred'} for m in s.scalars(select(Moto).order_by(Moto.plate))]
@app.get('/lookups/motos')
def moto_lookup(u:Admin=Depends(requires('contracts','maintenance')),s:Session=Depends(db)):
 return [{'id':m.id,'plate':m.plate,'brand':m.brand,'model':m.model,'km':m.km,'status':effective(s,m)} for m in s.scalars(select(Moto).order_by(Moto.plate))]
@app.post('/motos',status_code=201)
def new_moto(b:MotoData,u:Admin=Depends(requires('fleet')),s:Session=Depends(db)):
 m=Moto(**moto_values(b));s.add(m);s.flush();audit(s,u,'moto.created',m.id);s.commit();return dump(m)
@app.patch('/motos/{id}')
def edit_moto(id:str,b:MotoData,u:Admin=Depends(requires('fleet')),s:Session=Depends(db)):
 m=get(s,Moto,id,True);v=moto_values(b)
 if m.status=='transferred':fail(409,'Moto transferida: histórico preservado.')
 if links(s,m.id) or open_os(s,m.id):
  if v['status']!=m.status or v['plate']!=m.plate or v['renavam']!=m.renavam or v['chassis']!=m.chassis:fail(409,'Identificação e situação protegidas durante vínculo.')
 if v['km']<m.km:fail(422,'Quilometragem não pode diminuir.')
 for k,val in v.items():setattr(m,k,val)
 audit(s,u,'moto.updated',id);s.commit();return dump(m)
class CustomerData(BaseModel):
 name:str=Field(min_length=2,max_length=160);cpf:str=Field(min_length=11,max_length=18)
 phone:str=Field(default='',max_length=30);email:str=Field(default='',max_length=254)
 address:str=Field(default='',max_length=400);cnh:str=Field(default='',max_length=40)
 cnh_expiry:date|None=None;role:Literal['client','guarantor','both']='client'
def customer_values(b):
 v=b.model_dump();v['cpf']=re.sub(r'\D','',v['cpf'])
 if len(v['cpf'])!=11:fail(422,'Informe o CPF com 11 dígitos.')
 return v
@app.get('/customers')
def customers(u:Admin=Depends(requires('customers')),s:Session=Depends(db)):return [dump(c) for c in s.scalars(select(Customer).order_by(Customer.name))]
@app.get('/lookups/customers')
def customer_lookup(u:Admin=Depends(requires('contracts','finance')),s:Session=Depends(db)):
 q=select(Customer)
 if not allowed(s,u,'contracts'):q=q.where(Customer.id.in_(select(Contract.customer_id)))
 return [{'id':c.id,'name':c.name,'role':c.role} for c in s.scalars(q.order_by(Customer.name))]
@app.post('/customers',status_code=201)
def new_customer(b:CustomerData,u:Admin=Depends(requires('customers')),s:Session=Depends(db)):
 c=Customer(**customer_values(b));s.add(c);s.flush();audit(s,u,'customer.created',c.id);s.commit();return dump(c)
@app.patch('/customers/{id}')
def edit_customer(id:str,b:CustomerData,u:Admin=Depends(requires('customers')),s:Session=Depends(db)):
 c=get(s,Customer,id,True);v=customer_values(b)
 linked=s.scalar(select(Contract.id).where((Contract.customer_id==id)|(Contract.guarantor_id==id)).limit(1))
 if linked and (v['cpf']!=c.cpf or v['role']!=c.role):fail(409,'CPF e papel protegidos por histórico contratual.')
 for k,val in v.items():setattr(c,k,val)
 audit(s,u,'customer.updated',id);s.commit();return dump(c)
Period=Literal['daily','weekly','fortnightly','monthly']
def due_date(first:date,period:str,index:int):
 if period!='monthly':return first+timedelta(days={'daily':1,'weekly':7,'fortnightly':15}[period]*index)
 y,m=divmod(first.year*12+first.month-1+index,12)
 return date(y,m+1,min(first.day,calendar.monthrange(y,m+1)[1]))
class ContractData(BaseModel):
 customer_id:str;guarantor_id:str|None=None;moto_id:str
 period:Period;count:int=Field(ge=1,le=1095);installment_cents:int=Field(gt=0,le=100000000)
 first_due:date;deposit_cents:int=Field(gt=0,le=100000000)
 deposit_mode:Literal['refund','apply'];note:str=Field(default='',max_length=1000)
class Simulation(BaseModel):
 period:Period;count:int=Field(ge=1,le=1095);installment_cents:int=Field(gt=0,le=100000000)
 first_due:date;deposit_cents:int=Field(gt=0,le=100000000);deposit_mode:Literal['refund','apply']
def sim_values(b):
 if b.count>{'daily':1095,'weekly':260,'fortnightly':120,'monthly':60}[b.period]:fail(422,'Quantidade de parcelas acima do limite para a periodicidade.')
 try:last=due_date(b.first_due,b.period,b.count-1)
 except (ValueError,OverflowError):fail(422,'Data final inválida.')
 return {'total_installments_cents':b.count*b.installment_cents,'first_due':b.first_due,'last_due':last,'deposit_cents':b.deposit_cents,'deposit_mode':b.deposit_mode}
@app.post('/simulate')
def simulate(b:Simulation,u:Admin=Depends(requires('simulator'))):return sim_values(b)
def check_parties(s,b):
 c=get(s,Customer,b.customer_id)
 if c.role not in ('client','both'):fail(422,'Selecione um cliente.')
 if b.guarantor_id:
  g=get(s,Customer,b.guarantor_id)
  if g.id==c.id or g.role not in ('guarantor','both'):fail(422,'Selecione um fiador distinto.')
def deposit_summary(s,id):
 items=s.scalars(select(DepositMovement).where(DepositMovement.contract_id==id)).all()
 received=sum(x.amount_cents for x in items if x.kind=='receive')
 applied=sum(x.amount_cents for x in items if x.kind=='apply')
 refunded=sum(x.amount_cents for x in items if x.kind=='refund')
 return {'received_cents':received,'applied_cents':applied,'refunded_cents':refunded,'balance_cents':received-applied-refunded}
def contract_view(s,c):
 return {**dump(c),**deposit_summary(s,c.id),'total_cents':c.count*c.installment_cents,'last_due':due_date(c.first_due,c.period,c.count-1)}
@app.get('/contracts')
def contracts(u:Admin=Depends(requires('contracts')),s:Session=Depends(db)):
 return [contract_view(s,c) for c in s.scalars(select(Contract).order_by(Contract.created_at.desc()))]
@app.get('/lookups/contracts')
def contract_lookup(u:Admin=Depends(requires('finance')),s:Session=Depends(db)):
 return [{'id':c.id,'customer_id':c.customer_id} for c in s.scalars(select(Contract))]
@app.post('/contracts',status_code=201)
def new_contract(b:ContractData,u:Admin=Depends(requires('contracts')),s:Session=Depends(db)):
 sim_values(b);check_parties(s,b)
 m=get(s,Moto,b.moto_id,True)
 if effective(s,m)!='available':fail(409,'Moto indisponível para locação.')
 c=Contract(**b.model_dump());s.add(c);s.flush();audit(s,u,'contract.created',c.id);s.commit();return contract_view(s,c)
class DepositIn(BaseModel):
 amount_cents:int=Field(gt=0,le=100000000);reference:str=Field(min_length=1,max_length=160)
@app.post('/contracts/{id}/deposit/receive')
def receive_deposit(id:str,b:DepositIn,u:Admin=Depends(requires('contracts')),s:Session=Depends(db)):
 c=get(s,Contract,id,True);d=deposit_summary(s,id)
 if c.status not in ('draft','active') or d['received_cents']+b.amount_cents>c.deposit_cents:fail(409,'Recebimento de caução excede o valor contratado ou contrato encerrado.')
 s.add(DepositMovement(contract_id=id,kind='receive',**b.model_dump()));audit(s,u,'deposit.received',id);s.commit();return contract_view(s,c)
class ActivateIn(BaseModel):
 signed_and_delivered:bool
@app.post('/contracts/{id}/activate')
def activate(id:str,b:ActivateIn,u:Admin=Depends(requires('contracts')),s:Session=Depends(db)):
 c=get(s,Contract,id,True);m=get(s,Moto,c.moto_id,True)
 if c.status!='draft' or not b.signed_and_delivered:fail(409,'Confirme assinatura do contrato e entrega da moto.')
 if m.status!='available' or links(s,m.id,exclude=c.id) or open_os(s,m.id):fail(409,'Moto indisponível.')
 if deposit_summary(s,id)['balance_cents']!=c.deposit_cents:fail(409,'Registre a caução integral antes de ativar.')
 for i in range(c.count):
  s.add(Installment(contract_id=c.id,number=i+1,due=due_date(c.first_due,c.period,i),amount_cents=c.installment_cents))
 c.status='active';c.activated_at=now();audit(s,u,'contract.activated',id);s.commit();return contract_view(s,c)
def installment_views(s,contract_id=None):
 q=select(Installment)
 if contract_id:q=q.where(Installment.contract_id==contract_id)
 result=[]
 paid={id:amount for id,amount in s.execute(select(Payment.installment_id,func.sum(Payment.amount_cents)).group_by(Payment.installment_id))}
 for i in s.scalars(q.order_by(Installment.due,Installment.number)):
  paid_cents=int(paid.get(i.id,0));remaining=max(0,i.amount_cents-paid_cents)
  result.append({**dump(i),'paid_cents':paid_cents,'remaining_cents':remaining,'status':'paid' if not remaining else 'overdue' if i.due<today() else 'partial' if paid_cents else 'pending'})
 return result
@app.get('/installments')
def installments(contract_id:str|None=None,u:Admin=Depends(requires('contracts','finance')),s:Session=Depends(db)):return installment_views(s,contract_id)
class PaymentIn(BaseModel):
 amount_cents:int=Field(gt=0,le=100000000);method:Literal['PIX','Dinheiro','Cartão','Transferência'];reference:str=Field(default='',max_length=160)
@app.post('/installments/{id}/pay')
def pay(id:str,b:PaymentIn,u:Admin=Depends(requires('finance')),s:Session=Depends(db)):
 i=get(s,Installment,id);c=get(s,Contract,i.contract_id,True);i=get(s,Installment,id,True)
 if c.status!='active':fail(409,'Contrato não está ativo.')
 paid=s.scalar(select(func.coalesce(func.sum(Payment.amount_cents),0)).where(Payment.installment_id==id))
 if b.amount_cents>i.amount_cents-paid:fail(422,'Valor superior ao saldo da parcela.')
 s.add(Payment(installment_id=id,**b.model_dump()));audit(s,u,'installment.payment',id);s.commit()
 return next(x for x in installment_views(s,c.id) if x['id']==id)
class ApplyIn(BaseModel):
 confirm:bool;reference:str=Field(min_length=1,max_length=160)
@app.post('/contracts/{id}/deposit/apply')
def apply_deposit(id:str,b:ApplyIn,u:Admin=Depends(requires('contracts')),s:Session=Depends(db)):
 c=get(s,Contract,id,True)
 if c.status!='active' or c.deposit_mode!='apply' or not b.confirm:fail(409,'Abatimento não previsto ou não confirmado.')
 balance=deposit_summary(s,id)['balance_cents'];initial_balance=balance
 for i in sorted(installment_views(s,id),key=lambda x:x['number'],reverse=True):
  part=min(balance,i['remaining_cents'])
  if part:
   s.add(Payment(installment_id=i['id'],amount_cents=part,method='Caução',reference=b.reference))
   s.add(DepositMovement(contract_id=id,kind='apply',amount_cents=part,reference=b.reference))
   balance-=part
 if balance==initial_balance:fail(409,'Não há saldo para abatimento.')
 audit(s,u,'deposit.applied',id);s.commit();return contract_view(s,c)
@app.post('/contracts/{id}/deposit/refund')
def refund(id:str,b:DepositIn,u:Admin=Depends(requires('contracts')),s:Session=Depends(db)):
 c=get(s,Contract,id,True)
 if b.amount_cents>deposit_summary(s,id)['balance_cents']:fail(422,'Valor superior ao saldo da caução.')
 if c.status=='active':
  if any(x['remaining_cents'] for x in installment_views(s,id)):fail(409,'Quite as parcelas antes de devolver a caução.')
 elif c.status!='draft':fail(409,'Contrato já encerrado.')
 s.add(DepositMovement(contract_id=id,kind='refund',**b.model_dump()));audit(s,u,'deposit.refunded',id);s.commit();return contract_view(s,c)
class CloseIn(BaseModel):
 action:Literal['acquire','return','cancel'];confirmed:bool
@app.post('/contracts/{id}/close')
def close(id:str,b:CloseIn,u:Admin=Depends(requires('contracts')),s:Session=Depends(db)):
 c=get(s,Contract,id,True);m=get(s,Moto,c.moto_id,True)
 if not b.confirmed:fail(422,'Confirme a operação.')
 if deposit_summary(s,id)['balance_cents']!=0:fail(409,'Liquide a caução antes de encerrar.')
 if b.action=='cancel':
  if c.status!='draft':fail(409,'Somente rascunhos podem ser cancelados nesta etapa.')
  c.status='cancelled'
 else:
  if c.status!='active' or any(x['remaining_cents'] for x in installment_views(s,id)):fail(409,'Quite as parcelas antes de encerrar. A devolução antecipada será tratada em etapa própria.')
  if b.action=='acquire' and open_os(s,m.id):fail(409,'Finalize a manutenção antes de confirmar a transferência.')
  c.status='acquired' if b.action=='acquire' else 'returned';m.status='transferred' if b.action=='acquire' else 'available'
 c.closed_at=now();audit(s,u,'contract.'+c.status,id);s.commit();return contract_view(s,c)
@app.get('/maintenance')
def maintenance(u:Admin=Depends(requires('maintenance')),s:Session=Depends(db)):return [dump(x) for x in s.scalars(select(Maintenance).order_by(Maintenance.opened_at.desc()))]
SERVICE_LABELS={'oil':'Troca de óleo','oil_filter':'Filtro de óleo','air_filter':'Filtro de ar','review':'Revisão geral','tires':'Pneus','brakes':'Freios','transmission':'Relação / transmissão','spark_plug':'Vela de ignição','other':'Outros serviços'}
ServiceKind=Literal['oil','oil_filter','air_filter','review','tires','brakes','transmission','spark_plug','other']
class MaintenanceIn(BaseModel):
 moto_id:str;description:str=Field(min_length=3,max_length=1000);km:int=Field(ge=0);cost_cents:int=Field(default=0,ge=0,le=100000000)
@app.post('/maintenance',status_code=201)
def open_maintenance(b:MaintenanceIn,u:Admin=Depends(requires('maintenance'))):
 fail(410,'A abertura de O.S. foi desativada. Registre o serviço realizado em Manutenção.')

# Preventive reminders: any configured deadline may trigger an alert.
def plan_state(plan,m):
 if not plan.active:return 'inactive'
 if m.status=='transferred':return 'transferred'
 days=(plan.due_on-today()).days if plan.due_on else None
 kms=plan.due_km-m.km if plan.due_km is not None else None
 values=[x for x in (days,kms) if x is not None]
 if any(x<0 for x in values):return 'overdue'
 if any(x==0 for x in values):return 'due'
 if (days is not None and days<=7) or (kms is not None and kms<=500):return 'soon'
 return 'ok'
def plan_view(s,p,m):
 last=s.get(MaintenanceDetail,p.last_record_id) if p.last_record_id else None
 rec=s.get(Maintenance,p.last_record_id) if p.last_record_id else None
 return {**dump(p),'state':plan_state(p,m),'current_km':m.km,
 'last_service_on':last.performed_on if last else None,'last_service_km':rec.km if rec else None}
def service_view(s,r):
 d=s.get(MaintenanceDetail,r.id)
 return {**dump(r),'kind':d.kind if d else 'other','performed_on':d.performed_on if d else ((r.closed_at or r.opened_at).date()),'workshop':d.workshop if d else '','legacy':d is None}
def plan_rows(s):
 return [(p,m) for p,m in s.execute(select(MaintenancePlan,Moto).join(Moto,Moto.id==MaintenancePlan.moto_id))]
def maintenance_counts(s):
 states=[plan_state(p,m) for p,m in plan_rows(s)]
 return {'overdue':sum(x in ('overdue','due') for x in states),'soon':states.count('soon'),'ok':states.count('ok')}
@app.get('/maintenance/overview')
def maintenance_overview(u:Admin=Depends(requires('maintenance')),s:Session=Depends(db)):
 records=[service_view(s,r) for r in s.scalars(select(Maintenance).where(Maintenance.status=='closed'))]
 records.sort(key=lambda r:(r['performed_on'],str(r['opened_at'])),reverse=True)
 plans=[plan_view(s,p,m) for p,m in plan_rows(s)]
 plans.sort(key=lambda p:({'overdue':0,'due':0,'soon':1,'ok':2,'inactive':3,'transferred':4}.get(p['state'],5),str(p['due_on'] or '9999-12-31'),p['due_km'] or 0))
 legacy=[dump(x) for x in s.scalars(select(Maintenance).where(Maintenance.status=='open').order_by(Maintenance.opened_at))]
 return {'records':records,'plans':plans,'legacy_open':legacy,'counts':maintenance_counts(s),'total_cost_cents':sum(r['cost_cents'] for r in records)}
class PlanInput(BaseModel):
 due_on:date|None=None
 due_km:int|None=Field(default=None,ge=0,le=10000000)
 interval_days:int|None=Field(default=None,ge=1,le=3650)
 interval_km:int|None=Field(default=None,ge=1,le=1000000)
class PlanCreate(PlanInput):
 moto_id:str
 kind:ServiceKind
class PlanEdit(PlanInput):
 active:bool=True
def validate_plan(due_on,due_km,interval_days,interval_km):
 if due_on is None and due_km is None:fail(422,'Informe a próxima data ou quilometragem.')
 if interval_days is not None and due_on is None:fail(422,'Informe a próxima data para o intervalo em dias.')
 if interval_km is not None and due_km is None:fail(422,'Informe o próximo KM para o intervalo em quilometragem.')
def plan_for(s,moto_id,kind):
 return s.scalar(select(MaintenancePlan).where(MaintenancePlan.moto_id==moto_id,MaintenancePlan.kind==kind).with_for_update())
@app.post('/maintenance/plans',status_code=201)
def create_plan(b:PlanCreate,u:Admin=Depends(requires('maintenance')),s:Session=Depends(db)):
 m=get(s,Moto,b.moto_id,True)
 if m.status=='transferred':fail(409,'Moto transferida não pode receber nova programação.')
 validate_plan(b.due_on,b.due_km,b.interval_days,b.interval_km)
 if plan_for(s,m.id,b.kind):fail(409,'Já existe um controle desse serviço para esta moto. Edite-o na agenda.')
 p=MaintenancePlan(**b.model_dump(),active=True);s.add(p);s.flush();audit(s,u,'maintenance.plan_created',p.id);s.commit();return plan_view(s,p,m)
@app.patch('/maintenance/plans/{id}')
def edit_plan(id:str,b:PlanEdit,u:Admin=Depends(requires('maintenance')),s:Session=Depends(db)):
 p=get(s,MaintenancePlan,id);m=get(s,Moto,p.moto_id,True);p=get(s,MaintenancePlan,id,True)
 if m.status=='transferred' and b.active:fail(409,'Moto transferida não pode receber programação ativa.')
 if b.active:validate_plan(b.due_on,b.due_km,b.interval_days,b.interval_km)
 for k,v in b.model_dump().items():setattr(p,k,v)
 audit(s,u,'maintenance.plan_updated',id);s.commit();return plan_view(s,p,m)
class ServiceInput(BaseModel):
 moto_id:str
 kind:ServiceKind
 performed_on:date
 km:int=Field(ge=0,le=10000000)
 description:str=Field(default='',max_length=1000)
 workshop:str=Field(default='',max_length=160)
 cost_cents:int=Field(default=0,ge=0,le=100000000)
 schedule_action:Literal['ignore','schedule','finish']='ignore'
 next_due_on:date|None=None
 next_due_km:int|None=Field(default=None,ge=0,le=10000000)
 interval_days:int|None=Field(default=None,ge=1,le=3650)
 interval_km:int|None=Field(default=None,ge=1,le=1000000)
@app.post('/maintenance/records',status_code=201)
def record_service(b:ServiceInput,u:Admin=Depends(requires('maintenance')),s:Session=Depends(db)):
 m=get(s,Moto,b.moto_id,True)
 if b.performed_on>today():fail(422,'A data do serviço não pode estar no futuro.')
 if m.status=='transferred' and (b.km>m.km or b.schedule_action!='ignore'):fail(409,'Moto transferida: registre apenas o histórico sem alterar sua quilometragem ou agenda.')
 p=plan_for(s,m.id,b.kind) if b.schedule_action!='ignore' else None
 if p and p.last_record_id:
  last=s.get(MaintenanceDetail,p.last_record_id);last_rec=s.get(Maintenance,p.last_record_id)
  if (last and b.performed_on<last.performed_on) or (last_rec and b.km<last_rec.km):fail(409,'Serviço anterior ao último registro do plano. Registre somente como histórico.')
 due_on=b.next_due_on;due_km=b.next_due_km
 if b.schedule_action=='schedule':
  try:
   if due_on is None and b.interval_days is not None:due_on=b.performed_on+timedelta(days=b.interval_days)
  except OverflowError:fail(422,'Data do próximo serviço inválida.')
  if due_km is None and b.interval_km is not None:due_km=b.km+b.interval_km
  validate_plan(due_on,due_km,b.interval_days,b.interval_km)
  if due_on is not None and due_on<=b.performed_on:fail(422,'O próximo serviço deve ser posterior à data realizada.')
  if due_km is not None and (due_km<=b.km or due_km>10000000):fail(422,'O próximo KM deve ser superior à quilometragem do serviço.')
 if b.schedule_action=='finish' and p is None:fail(409,'Não existe programação anterior para concluir.')
 r=Maintenance(moto_id=m.id,description=b.description.strip() or SERVICE_LABELS[b.kind],km=b.km,cost_cents=b.cost_cents,status='closed',closed_at=now());s.add(r);s.flush()
 s.add(MaintenanceDetail(maintenance_id=r.id,kind=b.kind,performed_on=b.performed_on,workshop=b.workshop.strip()))
 if m.status!='transferred':m.km=max(m.km,b.km)
 if b.schedule_action=='schedule':
  if p is None:p=MaintenancePlan(moto_id=m.id,kind=b.kind);s.add(p)
  p.active=True;p.due_on=due_on;p.due_km=due_km;p.interval_days=b.interval_days;p.interval_km=b.interval_km;p.last_record_id=r.id
 elif b.schedule_action=='finish':p.active=False;p.last_record_id=r.id
 audit(s,u,'maintenance.recorded',r.id);s.commit();return service_view(s,r)
class ServiceCorrection(BaseModel):
 performed_on:date
 km:int=Field(ge=0,le=10000000)
 description:str=Field(default='',max_length=1000)
 workshop:str=Field(default='',max_length=160)
 cost_cents:int=Field(ge=0,le=100000000)
@app.patch('/maintenance/records/{id}')
def correct_service(id:str,b:ServiceCorrection,u:Admin=Depends(requires('maintenance')),s:Session=Depends(db)):
 r=get(s,Maintenance,id);m=get(s,Moto,r.moto_id,True);r=get(s,Maintenance,id,True)
 d=s.get(MaintenanceDetail,id)
 if r.status!='closed' or d is None:fail(409,'Registro anterior preservado sem alteração.')
 if b.performed_on>today() or (m.status=='transferred' and b.km>m.km):fail(422,'Data ou quilometragem inválida.')
 r.km=b.km;r.description=b.description.strip() or SERVICE_LABELS[d.kind];r.cost_cents=b.cost_cents
 d.performed_on=b.performed_on;d.workshop=b.workshop.strip()
 if m.status!='transferred':m.km=max(m.km,b.km)
 audit(s,u,'maintenance.record_corrected',id);s.commit();return service_view(s,r)
class OdometerInput(BaseModel):
 km:int=Field(ge=0,le=10000000)
@app.patch('/maintenance/motos/{id}/odometer')
def record_odometer(id:str,b:OdometerInput,u:Admin=Depends(requires('maintenance')),s:Session=Depends(db)):
 m=get(s,Moto,id,True)
 if m.status=='transferred':fail(409,'Moto transferida: quilometragem preservada.')
 if b.km<m.km:fail(422,'A quilometragem atual não pode diminuir.')
 m.km=b.km;audit(s,u,'moto.odometer_updated',id);s.commit();return {'id':m.id,'km':m.km}
class MaintenanceClose(BaseModel):
 km:int=Field(ge=0);cost_cents:int=Field(ge=0,le=100000000)
@app.post('/maintenance/{id}/close')
def close_maintenance(id:str,b:MaintenanceClose,u:Admin=Depends(requires('maintenance')),s:Session=Depends(db)):
 o=get(s,Maintenance,id,True);m=get(s,Moto,o.moto_id,True)
 if o.status!='open' or b.km<m.km:fail(409,'Ordem já encerrada ou quilometragem inválida.')
 o.status='closed';o.closed_at=now();o.km=b.km;o.cost_cents=b.cost_cents;m.km=b.km
 if m.status=='maintenance':m.status='available'
 audit(s,u,'maintenance.closed',id);s.commit();return dump(o)
def finance_totals(s):
 ins=installment_views(s)
 return {'receipts_cents':s.scalar(select(func.coalesce(func.sum(Payment.amount_cents),0)).where(Payment.method!='Caução')),
 'overdue_cents':sum(i['remaining_cents'] for i in ins if i['status']=='overdue'),
 'overdue_count':sum(i['status']=='overdue' for i in ins),'pending_cents':sum(i['remaining_cents'] for i in ins),
 'deposit_balance_cents':sum(deposit_summary(s,c.id)['balance_cents'] for c in s.scalars(select(Contract))),
 'deposit_applied_cents':s.scalar(select(func.coalesce(func.sum(DepositMovement.amount_cents),0)).where(DepositMovement.kind=='apply'))}
@app.get('/finance/summary')
def finance_summary(u:Admin=Depends(requires('finance')),s:Session=Depends(db)):
 return finance_totals(s)
@app.get('/dashboard')
def dashboard(u:Admin=Depends(requires('dashboard')),s:Session=Depends(db)):
 statuses={}
 for m in s.scalars(select(Moto)):
  status=effective(s,m);statuses[status]=statuses.get(status,0)+1
 return {'fleet':statuses,'active_contracts':s.scalar(select(func.count(Contract.id)).where(Contract.status=='active')),
 **finance_totals(s),
 'maintenance_cost_cents':s.scalar(select(func.coalesce(func.sum(Maintenance.cost_cents),0)).where(Maintenance.status=='closed')),'preventive':maintenance_counts(s)}
