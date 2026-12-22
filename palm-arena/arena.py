import random,asyncio,math,os,json,secrets,time
from aiohttp import web
from pathlib import Path
from math import sin,cos,dist
rooms={}
walls=[[0,-.25,0,32,.5,40],[0,3,-20,32,6,.5],[0,3,20,32,6,.5],[-16,3,0,.5,6,40],[16,3,0,.5,6,40]]
for k in [-1,1]:
 for j in [-1,1]:
  walls.extend([[k*5,1.35,j*7,4,2.7,2],[k*11,2,j*3,2,4,4],[k*9,.6,j*13,3,1.2,2]])
 walls.append([k*3,1,0,2,2,4])
# Breakable perimeter sections and two hollow buildings with doorways.
walls=[walls[0]]+[[i,3,z,4,6,.5] for i in range(-14,16,4) for z in (-20,20)]+[[x,3,i,.5,6,4] for x in (-16,16) for i in range(-18,20,4)]+walls[5:]
for sign in (-1,1):
 x=sign*11
 for z in [-9,9]:
  walls.extend([[x,4.1,z,5,.2,5],[x+sign*2.4,2,z,.2,4,5],[x-sign*2.4,3.15,z,.2,1.7,5]])
  for j in [-1,1]:
   walls.extend([[x,2,z+2.4*j,4.6,4,.2],[x-sign*2.4,1.15,z+1.65*j,.2,2.3,1.7]])
def bounds(w):return ([w[i]-w[i+3]*.5 for i in range(3)],[w[i]+w[i+3]*.5 for i in range(3)])
def split(w,low,high):
 lo,hi=bounds(w)
 if any(lo[j]>=high[j]-1e-6 or hi[j]<=low[j]+1e-6 for j in range(3)):return [w]
 out=[]
 def piece(a,b):
  if min(y-x for x,y in zip(a,b))>.012:
   out.append([round((x+y)*.5,5) for x,y in zip(a,b)]+[round(y-x,5) for x,y in zip(a,b)])
 for j in (1,0,2):
  if lo[j]<low[j]:
   end=hi[:];end[j]=low[j];piece(lo,end);lo[j]=low[j]
  if hi[j]>high[j]:
   start=lo[:];start[j]=high[j];piece(start,hi);hi[j]=high[j]
 return out
def carve(r,pos,d,k,radius,target,n):
 geo=r['geo'];result=[geo[0]]
 if k==0:
  axis=max(range(3),key=lambda j:abs(d[j]))
  w=geo[target];lo,hi=bounds(w)
  size=.135/n**.1
  end=pos[axis]+d[axis]*6
  end=clip(end,lo[axis],hi[axis])
  count=max(1,min(24,math.ceil(abs(end-pos[axis])*max(abs(d[j]/d[axis]) for j in range(3) if j!=axis)/size)))
  cuts=[]
  for idx in range(count):
   a=pos[axis]+(end-pos[axis])*idx/count;b=a+(end-pos[axis])/count
   mid=vec(pos,d,((a+b)*.5-pos[axis])/d[axis])
   low=[x-size for x in mid];high=[x+size for x in mid]
   low[axis]=min(a,b)-.012;high[axis]=max(a,b)+.012
   cuts.append((low,high))
 else:
  R=radius*.91
  cuts=[]
  for i in range(-2,3):
   half=R*[1,.91,.64][abs(i)]
   cuts.append(([pos[0]-half,pos[1]+(i-.5)*R*.4,pos[2]-half],[pos[0]+half,pos[1]+(i+.5)*R*.4,pos[2]+half]))
 for idx,w in enumerate(geo[1:],1):
  if k==0 and idx!=target or k==3 and any(abs(w[j]-pos[j])>R+w[j+3]*.5 for j in range(3)):
   result.append(w);continue
  pieces=[w]
  for low,high in cuts:pieces=[p for old in pieces for p in split(old,low,high)]
  result.extend(pieces)
 if len(result)>400:
  result=[result[0]]+sorted(result[1:],key=lambda w:w[3]*w[4]*w[5],reverse=True)[:399]
 if result!=geo:r['geo']=result;r['dirty']=True;r['settling']=True
def canwalk(q,geo):
 return abs(q[0])<15.62 and abs(q[2])<19.62 and not any(abs(q[0]-x)<w*.5+.34 and abs(q[2]-z)<d*.5+.34 and y-h*.5<1.83 and y+h*.5>.14 for x,y,z,w,h,d in geo[1:])
def settle(r):
 # Keep components that have a path to the floor through a face.
 blocks=r['geo'][1:];ground=[w for w in blocks if w[1]-w[4]/2<.001]
 pending=[w for w in blocks if w[1]-w[4]/2>=.001]
 for x,y,z,w,h,d in ground:
  if not pending:break
  left=[]
  for b in pending:
   if abs(b[0]-x)<=(b[3]+w)*.5+.0001 and abs(b[1]-y)<=(b[4]+h)*.5+.0001 and abs(b[2]-z)<=(b[5]+d)*.5+.0001:ground.append(b)
   else:left.append(b)
  pending=left
 if pending:r['geo']=[walls[0]]+ground
 r['settling']=False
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
def contact(p,o,d,radius=0):
 start=local(p,vec(o,offset(p),-1));ray=local(p,d)
 t,name=min((hit(start,ray,w,radius),key) for key,w in parts.items() if key not in p['lost'])
 return t,name,vec(start,ray,t),ray
def screen(p,o,d,radius=0):
 if not p['shield']:return 2
 normal=direction(p);center=vec(p['p'],normal,.83)
 dot=lambda a,b:sum(x*y for x,y in zip(a,b))
 denom=dot(d,normal)
 if denom<-.00001:
  s=(dot(vec(center,o,-1),normal)+radius)/denom
  if 0<=s<=1:
   diff=vec(vec(vec(o,d,s),normal,-radius),center,-1);x=abs(dot(diff,[cos(p['a']),0,sin(p['a'])]));y=math.sqrt(max(0,dot(diff,diff)-x*x))
   if max(y,.866025*x+y*.5)<=1.04+radius:return s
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
def blast(p,pos,radius,d,geo=walls):
 start=vec(pos,unit(d),-.045)
 origin=local(p,vec(start,offset(p),-1))
 def exposed(w):
  near=[clip(origin[j],w[j]-w[j+3]/2,w[j]+w[j+3]/2) for j in range(3)]
  path=vec(world(p,near),start,-1)
  if dist(origin,near)>radius or screen(p,start,path)<=1 or any(hit(start,path,w,0)<=1 for w in geo):return 99,near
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
HOUND_RADIUS=.8
def disk(radius):
 # Uniform by area. Sample once at launch, never again during steering.
 a=random.random()*math.tau;r=radius*math.sqrt(random.random())
 return r*cos(a),r*sin(a)

def target_point(shooter,enemy,k,length,offset):
 if k==1:
  center=vec(enemy['p'],[0,-.59,0])
  axis=unit(vec(center,shooter['p'],-1))
 else:
  axis=direction(shooter)
  center=vec(shooter['p'],axis,length)
 x,y,z=axis
 right=unit([-z,0,x]) if abs(x)+abs(z)>1e-6 else [1,0,0]
 up=[-y*right[2],x*right[2]-z*right[0],y*right[0]]
 return vec(vec(center,right,offset[0]),up,offset[1])

def guide(o,d,shooter,enemy,k,age,length,j,n,dt,offset=(0,0)):
 # Launch fan, bounded turn, then coast. No reacquisition after passing.
 f=age*23/length
 start=.16+.065*((j*.618034)%1)
 stop=start+.64
 if not start<f<stop:return d
 goal=target_point(shooter,enemy,k,length,offset)
 wanted=unit(vec(goal,o,-1));dp=sum(x*y for x,y in zip(wanted,d))
 if dp<0:return d
 strength=clip((f-start)/.14,0,1)*clip((stop-f)/.09,0,1)
 return unit(vec(d,vec(wanted,d,-1),min(.94,strength*min(1.1,680*dt/length))))
def player(i):
 return dict(p=[0,1.52,13 if not i else -13],a=math.pi*i,b=0,reserve=1.,leak=0.,holes=[],lost=[],hits=0,last="",out="",score=0,kind=0,hand=[],cluster=None,armed=False,charge=0,shield=False)
def reset(r):
 for i,p in enumerate(r['ps']):
  score=p['score'];p.update(player(i));p['score']=score
 r.update(botWait=7.,botAim=None,geo=walls[:],dirty=True,balls=[],end=0,events=[],inputs=[{},{}],cd=[0,0])
def lattice(frame,p,validate_only=False):
 try:
  center,basis,side,gap,f,edge=frame
  if type(side)!=int or side not in (1,2,4,8) or side>2**int(p['charge']/2):return
  if len(basis)!=3 or any(len(v)!=3 for v in [center,*basis]):return
  if any(type(x) not in (int,float) or abs(x)>40 or not math.isfinite(x) for v in [center,*basis,[gap,f,edge]] for x in v):return
  if dist(center,p['p'])>2 or not .65<=f<=1 or not 0<=gap<=.06 or (side>1 and gap<.002):return
  if any(abs(sum(x*y for x,y in zip(u,v))-(i==j))>.001 for i,u in enumerate(basis) for j,v in enumerate(basis)):return
  if abs(edge-.0861/side**.82)>.00001:return
  if validate_only:return frame
  line=[(k-(side-1)/2-(k%2-.5)*(1-f))*gap for k in range(side)]
  return [[center[a]+basis[0][a]*x+basis[1][a]*y+basis[2][a]*z for a in range(3)] for z in line for y in line for x in line],edge
 except (ValueError,IndexError,TypeError,KeyError,OverflowError):return

def nearby(r,o,delta):
 # Cache candidate walls for a two-metre cell, padded for bullet thickness.
 if r.get('indexed') is not r['geo']:r.update(indexed=r['geo'],bins={})
 key=(int(o[0]//2),int(o[2]//2))
 if key not in r['bins']:
  x,z=2*key[0]+1,2*key[1]+1
  r['bins'][key]=[(i,w) for i,w in enumerate(r['geo']) if abs(x-w[0])<=w[3]*.5+4 and abs(z-w[2])<=w[5]*.5+4]
 return r['bins'][key]

def fire_grid(r,i,grid,now,aim=None):
 ps=r['ps'];p=ps[i];a=p['a']
 starts,edge=grid;n=len(starts);d=direction(p)
 r['sent']=0
 k=p['kind'];length=max(2.,dist(p['p'],ps[1-i]['p']))
 if aim is None:aim=vec(p['p'],d,length)
 for j,start in enumerate(starts):
  angle=j*2.4
  if k in (1,2):
   lateral=.29*cos(angle) if n>1 else .19
   lift=.23+.21*sin(angle)
  else:
   spread=(.024 if k==0 else .062)*(j/max(n-1,1))**.5
   lateral=spread*cos(angle);lift=spread*sin(angle)
  ray=unit(vec(unit(vec(aim,start,-1)),[cos(a)*lateral,lift,sin(a)*lateral]))
  r['serial']=r.get('serial',0)+1
  size=edge*(.59 if k==3 else .43)
  path=vec(start,p['p'],-1)
  stop=min((hit(p['p'],path,w,size) for _,w in nearby(r,p['p'],path)),default=2)
  if stop<=1:start=vec(p['p'],path,stop)
  offset=disk(HOUND_RADIUS) if k in (1,2) and n>1 else (0,0)
  r['balls'].append([start,ray,i,k,now,n,length,r['serial'],j,size,offset])

def practice(r,dt,now):
 user,bot=r['ps']
 delta=vec(user['p'],bot['p'],-1)
 a=bot['a']=math.atan2(delta[0],-delta[2])
 if all(side+'前腕' in bot['lost'] for side in ('左','右')):
  bot.update(cluster=None,charge=0);return
 r['botWait']-=dt
 if r['botWait']>1.35:return
 if r['botAim'] is None:
  r['botAim']=vec(user['p'],[random.uniform(-.24,.24),random.uniform(-.65,-.47),0])
 if r['botWait']>0 or not bot['cluster']:
  side=-1 if '右前腕' in bot['lost'] else 1
  o=vec(bot['p'],[cos(a)*.4*side+.29*sin(a),-.12,sin(a)*.4*side-.29*cos(a)])
  bot['charge']=max(.01,1.35-r['botWait'])
  bot['cluster']=[o,[[cos(a),0,sin(a)],[0,1,0],[sin(a),0,-cos(a)]],1,0,1,.0861]
  return
 # Fire from the visible cube at the point picked before the wind-up.
 fire_grid(r,1,([bot['cluster'][0]],.0861),now,r['botAim'])
 bot.update(cluster=None,charge=0)
 r.update(botWait=random.uniform(6.,10.),botAim=None)

def step(r,dt,now):
 ps=r['ps']
 if r.get('settling'):settle(r)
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
  if i==1 and r['solo']:
   practice(r,dt,now)
   continue
  m=r['inputs'][i]
  if not m:continue
  a=p['a']=m['a'];p['b']=m['b'];p['kind']=m['k'];p['hand']=m['h']
  u,v=m['u'],m['v'];speed=dt*5*(.42**sum(x.endswith('すね') for x in p['lost']))/max(1,math.hypot(u,v))
  for axis,offset in [(0,cos(a)*u+sin(a)*v),(2,sin(a)*u-cos(a)*v)]:
   q=p['p'][:];q[axis]+=offset*speed
   if canwalk(q,r["geo"]):p['p']=q
  if now-m.get('seen',now)>.55 or len(m['h'])!=63 or all(v in p['lost'] for v in ('左前腕','右前腕')):
   m.update(c=False,fire=False);p['armed']=False
  if m['c'] and m.get('open'):p['armed']=True
  m['c']=m['c'] and p['armed']
  p['shield']=m['c'] and p['kind']==4
  if m['c']:p['charge']=min(6.5,p['charge']+dt)
  p["cluster"]=lattice(m.get("frame"),p,True) if m["c"] and not p["shield"] else None
  grid=lattice(m.get('frame'),p) if m.pop('fire',False) and p.get('armed') and not m['c'] else None
  if grid and now>r['cd'][i] and p['kind']!=4:
   r['cd'][i]=now+.52
   fire_grid(r,i,grid,now)
  if not m['c']:p['charge']=0;p['armed']=False
 live=[]
 for ball in r['balls']:
  o,d,i,k,t,n,length,serial,j,size,*extra=ball;enemy=ps[1-i]
  if t==now:live.append(ball);continue
  if now-t>3:continue
  if k in (1,2):d[:]=guide(o,d,ps[i],enemy,k,now-t,length,j,n,dt,*extra)
  delta=[x*dt*[32,23,23,17][k] for x in d]
  wall,target=2,-1
  for idx,w in nearby(r,o,delta):
   if abs(o[0]-w[0])>w[3]*.5+abs(delta[0])+size or abs(o[2]-w[2])>w[5]*.5+abs(delta[2])+size:continue
   f=hit(o,delta,w,size)
   if f<wall:wall,target=f,idx
  body=shield=2
  if abs(o[0]-enemy['p'][0])<2.6+abs(delta[0]) and abs(o[2]-enemy['p'][2])<2.6+abs(delta[2]):
   body,name,q,ray=contact(enemy,o,delta,size)
   shield=screen(enemy,o,delta,size)
  at=min(wall,body,shield)
  if at>1:
   o[:]=vec(o,delta)
   if abs(o[0])<17 and abs(o[2])<21:live.append(ball)
   continue
  pos=vec(o,delta,at);blocked=shield==at
  radius=3.6/n**.32 if k==3 else 0
  if len(r['events'])<32:
   normal=None
   if k==3 and not blocked and wall==at:
    w=r['geo'][target]
    axis=min(range(3),key=lambda j:abs(abs(pos[j]-w[j])-w[j+3]*.5-size))
    normal=[0,0,0];normal[axis]=1 if pos[axis]>w[axis] else -1
   r['events'].append([pos,4 if blocked else k,radius,normal])
  if blocked:continue
  if k==3:
   if dist(pos,enemy['p'])<radius+2:blast(enemy,pos,radius,d,r['geo'])
   carve(r,pos,d,k,radius,target,n)
  elif k==0 and wall<=body and target>0:carve(r,pos,d,k,radius,target,n)
  elif body<wall:pierce(enemy,name,q,ray,k,n)
  if defeat(r,1-i,now):return
 r['balls']=live
 if r.get('settling'):settle(r)
async def tick():
 while True:
  await asyncio.sleep(.025);now=time.monotonic()
  for r in list(rooms.values()):
   dt=clip(now-r['last'],0,.09);r['last']=now;step(r,dt,now)
   if now-r['sent']<.045:continue
   r['sent']=now
   msg=json.dumps(dict(geo=r['geo'] if r['dirty'] else None,ps=r['ps'],balls=[[[round(x,5) for x in b[0]],b[3],b[7],b[2],round(b[9],6)] for b in r['balls']],events=r['events'],ready=r['solo'] or len(r['ws'])==2),separators=(',',':'))
   r['dirty']=False;r['events']=[]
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
  await ws.send_json(dict(code=code,id=i,parts=parts,walls=r["geo"],solo=solo))
  async for msg in ws:
   if msg.type!=web.WSMsgType.TEXT:break
   o=json.loads(msg.data);h=o.get('h',[])
   if not isinstance(h,list) or len(h) not in (0,63) or any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>2 for x in h):continue
   if any(type(o.get(x)) not in (float,int) or not math.isfinite(o[x]) for x in ['a','b','u','v','k']):continue
   if r['inputs'][i].get('fire'):continue
   r['inputs'][i]=dict(seen=time.monotonic(),frame=o.get('frame'),open=o.get('open') is True,a=o['a']%math.tau,b=clip(o['b'],-1.35,1.35),u=clip(o['u'],-1,1),v=clip(o['v'],-1,1),k=clip(int(o['k']),0,4),h=h,still=bool(o.get('still')),c=bool(o.get('c')),fire=bool(o.get('fire') and o.get('closed')))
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

