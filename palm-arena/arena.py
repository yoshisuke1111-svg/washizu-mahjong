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
# Player-local coordinates, metres from ground. Shared with renderer.
parts={'頭':[0,1.66,0,.31,.32,.31],'胸':[0,1.30,0,.49,.4,.31],'腹':[0,.95,0,.43,.3,.28]}
cores={'伝達脳':[0,1.69,0,.19,.17,.19],'供給機関':[0,1.285,0,.155,.145,.15]}
for sign,name in [(-1,'左'),(1,'右')]:
 for part,x,y,z,w,h,d in [('上腕',.32,1.32,0,.15,.36,.19),('前腕',.353,1.025,-.065,.14,.29,.18),('腿',.133,.62,0,.194,.36,.23),('すね',.143,.22,-.025,.17,.44,.24)]:
  parts[name+part]=[sign*x,y,z,w,h,d]
def local(p,v):
 a=p['a'];x,y,z=v
 return [cos(a)*x+sin(a)*z,y,-sin(a)*x+cos(a)*z]
def offset(p):return [p['p'][0],0,p['p'][2]]
def world(p,v):
 a=p['a'];x,y,z=v
 return vec(offset(p),[cos(a)*x-sin(a)*z,y,sin(a)*x+cos(a)*z])
def contact(p,o,d):
 start=local(p,vec(o,offset(p),-1));ray=local(p,d)
 t,name=min((hit(start,ray,w,0),key) for key,w in parts.items() if key not in p['lost'])
 return t,name,vec(start,ray,t),ray
def screen(p,o,d):
 if not p['shield']:return 2
 normal=direction(p);center=vec(p['p'],normal,.83)
 dot=lambda a,b:sum(x*y for x,y in zip(a,b))
 denom=dot(d,normal)
 if denom<-.00001:
  s=dot(vec(center,o,-1),normal)/denom
  if 0<=s<=1:
   diff=vec(vec(o,d,s),center,-1);x=abs(dot(diff,[cos(p['a']),0,sin(p['a'])]));y=math.sqrt(max(0,dot(diff,diff)-x*x))
   if max(y,.866025*x+y*.5)<=1.04:return s
 return 2
def wound(p,key,q,rate):
 p['hits']+=1;p['last']=key
 p['holes']=(p['holes']+[[key,[round(x,4) for x in q],rate,5.]])[-32:]
def pierce(p,key,q,ray,k,n):
 depth=(.46 if k==0 else .215)/n**.12
 path=[x*depth for x in unit(ray)]
 wound(p,key,q,(5 if k==0 else 3)/n**.38)
 for name,w in cores.items():
  if hit(q,path,w,0)<=1:p['out']=name+'破壊'
def blast(p,pos,radius,d):
 start=vec(pos,unit(d),-.045)
 origin=local(p,vec(start,offset(p),-1))
 def exposed(w):
  near=[clip(origin[j],w[j]-w[j+3]/2,w[j]+w[j+3]/2) for j in range(3)]
  path=vec(world(p,near),start,-1)
  if dist(origin,near)>radius or screen(p,start,path)<=1 or any(hit(start,path,w,0)<=1 for w in walls):return 99,near
  return dist(origin,near),near
 for name,w in cores.items():
  if exposed(w)[0]<radius*.088:p['out']=name+'破壊'
 injuries=[]
 for name,w in parts.items():
  if name in p['lost']:continue
  gap,q=exposed(w)
  if gap>radius:continue
  if len(name)>1 and gap<radius*.116:
   for part in [name,{'上腕':name[0]+'前腕','腿':name[0]+'すね'}.get(name[1:])]:
    if part and part not in p['lost']:p['lost'].append(part)
   wound(p,name,q,9.)
  else:injuries.append((gap,name,q))
 for gap,name,q in sorted(injuries)[:3]:wound(p,name,q,5*(1-gap/radius))
 if p['lost']:p['last']=p['lost'][-1]+'欠損'
def defeat(r,i,now):
 p=r['ps'][i]
 if not p['out']:return False
 r['ps'][1-i]['score']+=1;r['end']=now+3.6;r['balls']=[];p['shield']=False;p['charge']=0
 return True
def guide(o,d,shooter,enemy,k,age,length,j,n,dt):
 # Launch fan, bounded turn, then coast. No reacquisition after passing.
 f=age*23/length
 if not .16<f<.84:return d
 goal=vec(enemy['p'],[0,-.43,0]) if k==1 else vec(shooter['p'],direction(shooter),length)
 if n>1:goal=vec(goal,[.31*cos(j*2.4),.34*sin(j*2.4),.19*sin(j)],(j/n)**.5)
 wanted=unit(vec(goal,o,-1));dp=sum(x*y for x,y in zip(wanted,d))
 if dp<-.1:return d
 strength=clip((f-.16)/.20,0,1)*clip((.84-f)/.12,0,1)
 return unit(vec(d,vec(wanted,d,-1),min(.94,strength*min(1.1,680*dt/length))))
def player(i):
 return dict(p=[0,1.52,13 if not i else -13],a=math.pi*i,b=0,reserve=1.,leak=0.,holes=[],lost=[],hits=0,last="",out="",score=0,kind=0,hand=[],charge=0,shield=False)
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
  ps[1]['p'][0]=0 if r['inputs'][0].get('still') else 1.25*sin(now*.65)
 for i,p in enumerate(ps):
  for h in p['holes']:h[3]=max(0,h[3]-dt)
  p['leak']=sum(h[2] for h in p['holes'] if h[3]>0)/100
  p['reserve']=max(0,p['reserve']-dt*p['leak'])
  if not p['reserve']:p['out']='トリオン漏出過多'
  if defeat(r,i,now):return
  m=r['inputs'][i]
  if not m:continue
  a=p['a']=m['a'];p['b']=m['b'];p['kind']=m['k'];p['hand']=m['h']
  u,v=m['u'],m['v'];speed=dt*5*(.42**sum(x.endswith('すね') for x in p['lost']))/max(1,math.hypot(u,v))
  for axis,offset in [(0,cos(a)*u+sin(a)*v),(2,sin(a)*u-cos(a)*v)]:
   q=p['p'][:];q[axis]+=offset*speed
   if all(hit(q,[0]*3,w,.36)>1 for w in walls[1:]):p['p']=q
  p['shield']=m['c'] and p['kind']==4
  if m['c']:p['charge']=min(10,p['charge']+dt)
  if m.pop('fire',False) and now>r['cd'][i] and p['kind']!=4:
   r['cd'][i]=now+.52
   n=min(32,4**int(p['charge']/2));d=direction(p)
   k=p['kind'];length=max(2.,dist(p['p'],ps[1-i]['p']))
   for j in range(n):
    angle=j*2.4
    if k in (1,2):
     lateral=.29*cos(angle) if n>1 else .19
     lift=.23+.21*sin(angle)
    else:
     spread=(.024 if k==0 else .062)*(j/max(n-1,1))**.5
     lateral=spread*cos(angle);lift=spread*sin(angle)
    ray=unit(vec(d,[cos(a)*lateral,lift,sin(a)*lateral]))
    r['serial']=r.get('serial',0)+1
    r['balls'].append([p['p'][:],ray,i,k,now,n,length,r['serial'],j])
  if not m['c']:p['charge']=0
 live=[]
 for ball in r['balls']:
  o,d,i,k,t,n,length,serial,j=ball;enemy=ps[1-i]
  if now-t>3:continue
  if k in (1,2):d[:]=guide(o,d,ps[i],enemy,k,now-t,length,j,n,dt)
  delta=[x*dt*[32,23,23,17][k] for x in d]
  wall=min(hit(o,delta,w,.04 if k==3 else .008) for w in walls)
  body,name,q,ray=contact(enemy,o,delta)
  shield=screen(enemy,o,delta)
  at=min(wall,body,shield)
  if at>1:o[:]=vec(o,delta);live.append(ball);continue
  pos=vec(o,delta,at);blocked=shield==at
  radius=3.6/n**.32 if k==3 else 0
  if len(r['events'])<32:r['events'].append([pos,4 if blocked else k,radius])
  if blocked:continue
  if k==3:blast(enemy,pos,radius,d)
  elif body<wall:pierce(enemy,name,q,ray,k,n)
  if defeat(r,1-i,now):return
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
  await ws.send_json(dict(code=code,id=i,parts=parts,walls=walls,solo=solo))
  async for msg in ws:
   if msg.type!=web.WSMsgType.TEXT:break
   o=json.loads(msg.data);h=o.get('h',[])
   if not isinstance(h,list) or len(h) not in (0,63) or any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>2 for x in h):continue
   if any(type(o.get(x)) not in (float,int) or not math.isfinite(o[x]) for x in ['a','b','u','v','k']):continue
   r['inputs'][i]=dict(a=o['a']%math.tau,b=clip(o['b'],-1.35,1.35),u=clip(o['u'],-1,1),v=clip(o['v'],-1,1),k=clip(int(o['k']),0,4),h=h,still=bool(o.get('still')),c=bool(o.get('c')),fire=bool(o.get('fire') or r['inputs'][i].get('fire')))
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

