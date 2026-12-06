import os, sqlite3, secrets, hashlib, hmac, time, re, json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import requests
ROOT=Path(__file__).parent
DB=os.getenv('DATABASE_PATH',str(ROOT/'rapid.db'))
app=FastAPI(docs_url=None,redoc_url=None)
COINS=[('btc','btc','Bitcoin'),('eth','eth','Ethereum'),('usdt','eth','Tether'),('usdt','trx','Tether'),('usdc','eth','USD Coin'),('usdc','sol','USD Coin'),('sol','sol','Solana'),('ltc','ltc','Litecoin'),('xrp','xrp','XRP'),('doge','doge','Dogecoin'),('trx','trx','TRON'),('bnb','bsc','BNB'),('pol','polygon','Polygon'),('bch','bch','Bitcoin Cash')]
SCHEMA='''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT,role TEXT DEFAULT 'user', suspended INTEGER DEFAULT 0); CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER,expires INTEGER); CREATE TABLE IF NOT EXISTS swaps(id TEXT PRIMARY KEY,user_id INTEGER,provider_id TEXT UNIQUE,details TEXT,created INTEGER); CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY,user_id INTEGER,message TEXT,status TEXT DEFAULT 'open'); CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY,actor INTEGER,event TEXT,created INTEGER); CREATE TABLE IF NOT EXISTS disabled(pair TEXT PRIMARY KEY);'''
def db():
 c=sqlite3.connect(DB);c.row_factory=sqlite3.Row;return c
def password(p,s=None):
 s=s or secrets.token_hex(16);return s+':'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(s),n=16384,r=8,p=1).hex()
def init():
 with db() as c:
  c.executescript(SCHEMA)
  e,p=os.getenv('ADMIN_EMAIL'),os.getenv('ADMIN_PASSWORD')
  if e and p and len(p)>=16: c.execute("INSERT OR IGNORE INTO users(email,password,role) VALUES(?,?,'admin')",(e.lower(),password(p)))
init()
def user(r,admin=False):
 t=r.cookies.get('rs_session','')
 with db() as c: u=c.execute('SELECT users.* FROM users JOIN sessions ON users.id=sessions.user_id WHERE token=? AND expires>? AND suspended=0',(hashlib.sha256(t.encode()).hexdigest(),int(time.time()))).fetchone()
 if not u: raise HTTPException(401,'Sign in required')
 if admin and u['role']!='admin': raise HTTPException(403,'Admin access required')
 return u
@app.middleware('http')
async def protection(r,call_next):
 if r.method in ('POST','PUT','DELETE','PATCH'):
  if r.headers.get('sec-fetch-site')=='cross-site' or r.headers.get('content-type','').split(';')[0]!='application/json': return JSONResponse({'detail':'Request rejected'},403)
  origin=r.headers.get('origin'); expected=os.getenv('PUBLIC_ORIGIN',str(r.base_url).rstrip('/'))
  if origin and origin!=expected: return JSONResponse({'detail':'Origin rejected'},403)
 resp=await call_next(r);resp.headers['X-Content-Type-Options']='nosniff';resp.headers['X-Frame-Options']='DENY';resp.headers['Cache-Control']='no-store';return resp
@app.get('/api/config')
def config(): return {'coins':COINS,'provider':bool(os.getenv('SIMPLESWAP_API_KEY')),'execution':bool(os.getenv('SIMPLESWAP_API_KEY') and os.getenv('ENABLE_LIVE_SWAPS')=='yes')}
@app.post('/api/register')
async def register(r:Request):
 d=await r.json(); e=str(d.get('email','')).strip().lower();p=str(d.get('password',''))
 if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',e) or not 12<=len(p)<=128: raise HTTPException(400,'Valid email and password of 12–128 characters required')
 try:
  with db() as c:c.execute('INSERT INTO users(email,password) VALUES(?,?)',(e,password(p)))
 except sqlite3.IntegrityError:raise HTTPException(409,'Account unavailable')
 return {'message':'Account created. Sign in.'}
@app.post('/api/login')
async def login(r:Request):
 d=await r.json();p=str(d.get('password',''));e=str(d.get('email','')).lower().strip()
 with db() as c:
  u=c.execute('SELECT * FROM users WHERE email=?',(e,)).fetchone()
  if not u or u['suspended'] or len(p)>128 or not hmac.compare_digest(password(p,u['password'].split(':')[0]),u['password']):raise HTTPException(401,'Invalid credentials')
  t=secrets.token_urlsafe(32);c.execute('INSERT INTO sessions VALUES(?,?,?)',(hashlib.sha256(t.encode()).hexdigest(),u['id'],int(time.time())+86400))
 resp=JSONResponse({'email':e,'role':u['role']});resp.set_cookie('rs_session',t,httponly=True,secure=os.getenv('COOKIE_SECURE','yes')=='yes',samesite='strict',max_age=86400);return resp
@app.post('/api/logout')
def logout(r:Request):
 with db() as c:c.execute('DELETE FROM sessions WHERE token=?',(hashlib.sha256(r.cookies.get('rs_session','').encode()).hexdigest(),))
 resp=JSONResponse({'message':'Signed out'});resp.delete_cookie('rs_session');return resp
@app.get('/api/me')
def me(r:Request):
 u=user(r);return {'email':u['email'],'role':u['role']}
def provider(path,params=None,body=None):
 key=os.getenv('SIMPLESWAP_API_KEY')
 if not key:raise HTTPException(503,'Exchange provider not configured. No live quote available.')
 try:
  resp=requests.request('POST' if body is not None else 'GET','https://api.simpleswap.io/v3/'+path,params=params,json=body,headers={'x-api-key':key,'accept':'application/json'},timeout=15);resp.raise_for_status();return resp.json()
 except (requests.RequestException,ValueError):raise HTTPException(502,'Provider request failed. Do not send funds; contact support if an order was attempted.')
def pair(d):
 a=str(d.get('from','')).split(':');b=str(d.get('to','')).split(':');allowed=[list(x[:2]) for x in COINS]
 if a not in allowed or b not in allowed or a==b:raise HTTPException(400,'Invalid pair')
 try:
  n=Decimal(str(d.get('amount','')));assert n.is_finite() and 0<n<=Decimal('1000000000000')
 except (InvalidOperation,AssertionError):raise HTTPException(400,'Invalid amount')
 with db() as c:
  if c.execute('SELECT 1 FROM disabled WHERE pair=?',(':'.join(a)+'>'+':'.join(b),)).fetchone():raise HTTPException(400,'Pair disabled')
 return dict(tickerFrom=a[0],networkFrom=a[1],tickerTo=b[0],networkTo=b[1],amount=str(n),fixed=d.get('fixed') is True,reverse=False)
@app.post('/api/quote')
async def quote(r:Request):
 p=pair(await r.json());q={k:str(v).lower() if isinstance(v,bool) else v for k,v in p.items()};return {'estimate':provider('estimates',q),'limits':provider('ranges',{k:v for k,v in q.items() if k!='amount'})}
@app.post('/api/swaps')
async def create(r:Request):
 u=user(r);d=await r.json();p=pair(d)
 if os.getenv('ENABLE_LIVE_SWAPS')!='yes':raise HTTPException(503,'Live execution disabled. No deposit address generated.')
 # Execution deliberately gated until provider schema and address validation are certified.
 raise HTTPException(503,'Exchange execution requires provider certification and wallet validation implementation.')
@app.get('/api/swaps')
def swaps(r:Request):
 u=user(r)
 with db() as c:return [dict(x) for x in c.execute('SELECT id,provider_id,details,created FROM swaps WHERE user_id=? ORDER BY created DESC',(u['id'],))]
@app.get('/api/swaps/{id}')
def track(id:str,r:Request):
 u=user(r)
 with db() as c:s=c.execute('SELECT * FROM swaps WHERE id=? AND (user_id=? OR ?=\'admin\')',(id,u['id'],u['role'])).fetchone()
 if not s:raise HTTPException(404,'Exchange not found')
 return provider('exchanges/'+s['provider_id'])
@app.post('/api/tickets')
async def ticket(r:Request):
 u=user(r);d=await r.json();m=str(d.get('message','')).strip()
 if not 1<=len(m)<=4000:raise HTTPException(400,'Enter a message')
 with db() as c:c.execute('INSERT INTO tickets(user_id,message) VALUES(?,?)',(u['id'],m))
 return {'message':'Support request recorded'}
@app.get('/api/admin')
def admin(r:Request):
 user(r,True)
 with db() as c:return {k:[dict(x) for x in c.execute(q)] for k,q in {'users':'SELECT id,email,role,suspended FROM users','transactions':'SELECT * FROM swaps','tickets':'SELECT * FROM tickets','logs':'SELECT * FROM logs','disabled':'SELECT * FROM disabled'}.items()}
@app.post('/api/admin/suspend')
async def suspend(r:Request):
 u=user(r,True);d=await r.json();i=int(d.get('id',0));v=int(d.get('suspended') is True)
 with db() as c:
  c.execute("UPDATE users SET suspended=? WHERE id=? AND role='user'",(v,i));c.execute('DELETE FROM sessions WHERE user_id=? AND ?=1',(i,v));c.execute('INSERT INTO logs(actor,event,created) VALUES(?,?,?)',(u['id'],f'Account {i} suspended={v}',int(time.time())))
 return {'message':'Account setting saved'}
app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
@app.get('/')
def home():return FileResponse(ROOT/'static/index.html')
