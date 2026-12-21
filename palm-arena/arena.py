import asyncio,math,os,json,secrets,time
from aiohttp import web
from pathlib import Path
from math import sin,cos,dist
rooms={}
walls=[[0,-.25,0,32,.5,40],[0,3,-20,32,6,.5],[0,3,20,32,6,.5],[-16,3,0,.5,6,40],[16,3,0,.5,6,40]]
for k in [-1,1]:
 for j in [-1,1]:
  walls.extend([[k*5,1.35,j*7,4,2.7,2],[k*11,2,j*3,2,4,4],[k*9,.6,j*13,3,1.2,2]])
 walls.append([k*3,1,0,2,2,4])
def clip(x,a,b):return max(a,min(x,b))
def vec(a,b,t=1):return [x+t*y for x,y in zip(a,b)]
def unit(a):
 n=math.hypot(*a) or 1
 return [i/n for i in a]
def direction(p):
 a,b=p['a'],p['b']
 return [sin(a)*cos(b),sin(b),-cos(a)*cos(b)]
def hit(o,d,w,r=.04):
 lo,hi=0,1
 for i in range(3):
  x=w[i]-o[i];h=w[i+3]/2+r
  if abs(d[i])<1e-9:
   if abs(x)>h:return 2
  else:
   a,b=(x-h)/d[i],(x+h)/d[i]
   lo=max(lo,min(a,b));hi=min(hi,max(a,b))
   if lo>hi:return 2
 return lo
def player(i):
 return dict(p=[0,1.52,13 if not i else -13],a=math.pi*i,b=0,hp=100,score=0,kind=0,hand=[],charge=0,shield=False)
def reset(r):
 for i,p in enumerate(r['ps']):
  score=p['score'];p.update(player(i));p['score']=score
 r.update(balls=[],end=0,events=[],inputs=[{},{}],cd=[0,0])
def step(r,dt,now):
 ps=r['ps']
 if r['end']:
  if now>=r['end']:reset(r)
  return
 if not r['solo'] and len(r['ws'])<2:return
 if r['solo']:
  ps[1]['p'][0]=1.25*sin(now*.65)
 for i,p in enumerate(ps):
  m=r['inputs'][i]
  if not m:continue
  a=p['a']=m['a'];p['b']=m['b'];p['kind']=m['k'];p['hand']=m['h']
  u,v=m['u'],m['v'];speed=dt*5/max(1,math.hypot(u,v))
  for axis,offset in [(0,cos(a)*u+sin(a)*v),(2,sin(a)*u-cos(a)*v)]:
   q=p['p'][:];q[axis]+=offset*speed
   if all(hit(q,[0]*3,w,.36)>1 for w in walls[1:]):p['p']=q
  p['shield']=m['c'] and p['kind']==4
  if m['c']:p['charge']=min(10,p['charge']+dt)
  if m.pop('fire',False) and now>r['cd'][i] and p['kind']!=4:
   r['cd'][i]=now+.52
   n=min(32,4**int(p['charge']/2));d=direction(p)
   for j in range(n):
    spread=.045*(j/max(n-1,1))**.5
    ray=unit(vec(d,[cos(a)*cos(j*2.4),sin(j*2.4),sin(a)*cos(j*2.4)],spread))
    r['serial']=r.get('serial',0)+1
    r['balls'].append([p['p'][:],ray,i,p['kind'],now,n,ps[1-i]['p'][:],r['serial']])
  if not m['c']:p['charge']=0
 live=[]
 for ball in r['balls']:
  o,d,i,k,t,n,lock,serial=ball;enemy=ps[1-i];ep=enemy['p']
  if now-t>3:continue
  if k in (1,2):
   goal=lock if k==1 else vec(ps[i]['p'],direction(ps[i]),30)
   d[:]=unit(vec(d,unit(vec(goal,o,-1)),dt*8))
  delta=[x*dt*(18 if k==3 else 27) for x in d]
  wall=min(hit(o,delta,w) for w in walls)
  body=hit(o,delta,[ep[0],.91,ep[2],.74,1.82,.74])
  shield=2
  if enemy['shield']:
   normal=direction(enemy);center=vec(ep,normal,.83)
   dot=lambda a,b:sum(x*y for x,y in zip(a,b))
   denom=dot(delta,normal)
   if denom<-.00001:
    s=dot(vec(center,o,-1),normal)/denom
    if 0<=s<=1:
     diff=vec(vec(o,delta,s),center,-1);x=abs(dot(diff,[cos(enemy['a']),0,sin(enemy['a'])]));y=math.sqrt(max(0,dot(diff,diff)-x*x))
     if max(y,.866025*x+y*.5)<=1.04:shield=s
  at=min(wall,body,shield)
  if at>1:o[:]=vec(o,delta);live.append(ball);continue
  pos=vec(o,delta,at);blocked=shield==at
  if len(r['events'])<24:r['events'].append([pos,4 if blocked else k])
  damage=[26,21,23,36][k] if body==at and body<wall else 0
  if not damage and k==3 and dist(pos,ep)<3.4:
   back=vec(pos,d,-.08);path=vec(ep,back,-1)
   if all(hit(back,path,w,0)>1 for w in walls):damage=30*(1-dist(pos,ep)/3.4)
  if not blocked:enemy['hp']=max(0,enemy['hp']-damage/n)
  if enemy['hp']<=0:
   ps[i]['score']+=1;r['end']=now+2.6;r['balls']=[];return
 r['balls']=live
async def tick():
 while True:
  await asyncio.sleep(.025);now=time.monotonic()
  for r in list(rooms.values()):
   dt=clip(now-r['last'],0,.09);r['last']=now;step(r,dt,now)
   if now-r['sent']<.045:continue
   r['sent']=now
   msg=json.dumps(dict(ps=r['ps'],balls=[[b[0],b[3],b[7],b[2]] for b in r['balls']],events=r['events'],ready=r['solo'] or len(r['ws'])==2),separators=(',',':'))
   r['events']=[]
   for ws in list(r['ws'].values()):
    if not ws.closed:
     try:await asyncio.wait_for(ws.send_str(msg),.15)
     except Exception:await ws.close()
async def socket(req):
 ws=web.WebSocketResponse(heartbeat=12,max_msg_size=4096);await ws.prepare(req)
 code=req.query.get('code','').upper();solo=code=='SOLO'
 if solo or not code:
  code=secrets.token_hex(4).upper()
  while code in rooms:code=secrets.token_hex(4).upper()
  rooms[code]=dict(ps=[player(0),player(1)],solo=solo,ws={},last=time.monotonic(),sent=0);reset(rooms[code])
 elif code not in rooms or rooms[code]['solo'] or len(rooms[code]['ws'])==2:
  await ws.send_json(dict(error='部屋が存在しないか満員です'));await ws.close();return ws
 r=rooms[code];i=int(0 in r['ws']);r['ws'][i]=ws
 try:
  await ws.send_json(dict(code=code,id=i,walls=walls,solo=solo))
  async for msg in ws:
   if msg.type!=web.WSMsgType.TEXT:break
   o=json.loads(msg.data);h=o.get('h',[])
   if not isinstance(h,list) or len(h) not in (0,63) or any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>2 for x in h):continue
   if any(type(o.get(x)) not in (float,int) or not math.isfinite(o[x]) for x in ['a','b','u','v','k']):continue
   r['inputs'][i]=dict(a=o['a']%math.tau,b=clip(o['b'],-1.35,1.35),u=clip(o['u'],-1,1),v=clip(o['v'],-1,1),k=clip(int(o['k']),0,4),h=h,c=bool(o.get('c')),fire=bool(o.get('fire') or r['inputs'][i].get('fire')))
 except (ValueError,TypeError,AttributeError,ConnectionError):pass
 finally:
  r['ws'].pop(i,None);reset(r)
  if not r['ws']:rooms.pop(code,None)
 return ws
async def home(req):return web.FileResponse(Path(__file__).with_name('index.html'))
async def health(req):return web.Response(text='ok')
async def start(app):app['loop']=asyncio.create_task(tick())
if __name__=='__main__':
 app=web.Application();app.on_startup.append(start);app.router.add_get('/',home);app.router.add_get('/ws',socket);app.router.add_get('/health',health);web.run_app(app,host='0.0.0.0',port=int(os.getenv('PORT','8088')))

