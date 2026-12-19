"""打包本地试声页。仅从候选清单读取，不确认人选，不发起生成。"""
from pathlib import Path
import json,hashlib,base64,wave,subprocess,array,os,tempfile,sys,io
S=Path(__file__).resolve().parents[1];W=S.parent;L=S/'assets/声线库';R=S/'assets/角色库'
def load(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):
 with tempfile.NamedTemporaryFile('w',dir=p.parent,delete=False,encoding='utf-8') as fp:fp.write(v)
 os.replace(fp.name,p)
def pack(x):return json.dumps(x,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
def audio(path):
 raw=path.read_bytes()
 with wave.open(io.BytesIO(raw),'rb') as f:
  assert f.getnchannels()==1 and f.getsampwidth()==2
  dur=round(f.getnframes()/f.getframerate(),5)
  frames=array.array('h');frames.frombytes(f.readframes(f.getnframes()))
 bins=54
 vals=[max(map(abs,frames[n*len(frames)//bins:(n+1)*len(frames)//bins])) for n in range(bins)]
 return dict(length=dur,peaks=[round((n/max(vals))**.73,4) for n in vals],audio='data:audio/wav;base64,'+base64.b64encode(raw).decode())
def thumb(pic):
 p=W/pic['path']
 if pic.get('approvedSha256') and pic['approvedSha256']!=sha(p):raise ValueError('人物图与批复不符 '+str(p))
 jpg=subprocess.check_output(['ffmpeg','-nostdin','-loglevel','error','-i',str(p),'-vf','scale=640:-2:flags=lanczos','-frames:v','1','-c:v','mjpeg','-q:v','3','-f','image2pipe','-'])
 return 'data:image/jpeg;base64,'+base64.b64encode(jpg).decode()
def build():
 current=L/'当期候选.json';fixed=L/'已确认.json'
 library=load(current)['roles'];src=load(R/'登记.json');old=S/'历史/试声04前/真假西游记_角色选声.html'
 basehtml=old.read_text()
 prefix='const catalog=';a=basehtml.index(prefix)+len(prefix)
 legacy,n=json.JSONDecoder().raw_decode(basehtml[a:])
 saved={k:v['code'] for k,v in load(fixed)['roles'].items() if v.get('confirmed') is True}
 rev=sha(fixed);digest=sha(current)
 config=load(L/'试声04/展示.json')
 titles={k['ep']:k['title'] for k in src['episodes']}
 bundle=[]
 for k,m in config.items():
  who=next(x for x in src['entries'] if x['id']==k);name=who['role'];v=library[name]
  first=next(iter(v.values()))['samples'];lines=[s['text'] for s in first];types=[s['emotion'] for s in first];shots=[s['shot'] for s in first]
  photos=[thumb(who['images'][m['pictures'][key]]) for key in types]
  hints=[m['notes'][key] for key in types]
  reference=None
  if k=='GY':reference=audio(L/'试声04/定音/GY_观音_A.wav')
  items=[]
  for code,s in v.items():
   assert code==s['code'] and sha(L/s['reference']['path'])==s['reference']['sha256']
   assert [(z['shot'],z['text'],z['emotion']) for z in s['samples']]==list(zip(shots,lines,types))
   for z in s['samples']:assert sha(L/z['path'])==z['sha256'],z['path']
   items.append(dict(code=code,label=s['description'],note=s['actingNote'],files=[audio(L/z['path']) for z in s['samples']]))
  bundle.append(dict(name=name,id=k,chapter=titles[shots[0].split('-')[1]],types=types,photos=photos,shots=shots,lines=lines,hints=hints,items=items,ref=reference))
 main=dict(roles=bundle,digest=digest,rev=rev,saved={r['name']:saved[r['name']] for r in bundle if r['name'] in saved})
 tpl=(S/'模板/新角色试声.html').read_text();assert tpl.count('/*DATA*/{}')==1
 for r in bundle:
  f=json.loads(json.dumps(r['items']))
  for obj in f:
   for el in obj['files']:el['peaks']=[round(b*.37,3) for b in el['peaks']]
  legacy['roles'].append(dict(name=r['name'],types=r['types'],section='本期新角',photo=r['photos'][0],lines=r['lines'],items=f,ref=['第七十三回 · 观音劝阻',r['ref']['audio']] if r['ref'] else None))
 legacy.update(digest=digest,saved=saved,version='试声04')
 for r in legacy['roles']:
  assert set(k['code'] for k in r['items'])==set(library[r['name']]),r['name']
  for c in r['items']:
   assert len(c['files'])==len(library[r['name']][c['code']]['samples'])
 assert set(x['name'] for x in legacy['roles'])==set(library)
 shell=basehtml[:a]+'@PAYLOAD@'+basehtml[a+n:]
 shell=shell.replace('系列声线 · 合选 03','<a id="newpage" style="color:inherit;text-decoration:underline;text-underline-offset:3px" href="真假西游记_四人试声.html">本轮四人试声 ↗</a>')
 shell=shell.replace("let choices={},saved=", """if(online)document.querySelector('#newpage').href='four'
let choices={},saved=""")
 shell=shell.replace("r.lines.length>1?'两段对白':'对白节选'","r.lines.length>1?r.lines.length+' 段对白':'对白试听'")
 shell=shell.replace("Q('#acting').hidden=roles[idx].lines.length<2;","""Q('#compare .sub').textContent=roles[idx].section==='本期新角'?'试声 04 · 同句 A / B / C':roles[idx].name==='悟空'?'B 高亢灵动 · D / E 复试听样':'D 沿用本系列音色　·　E 新设计'
 Q('#acting').hidden=roles[idx].lines.length<2;""")
 shell=shell.replace("+' · 各听两句'","+ ' · 连听'")
 shell=shell.replace('const payload={digest:catalog.digest,choices};',"""const payload={digest:catalog.digest,rev,choices:Object.fromEntries(roles.filter(z=>choices[z.name]&&(!online||choices[z.name]!==saved[z.name])).map(z=>[z.name,choices[z.name]]))};""")
 shell=shell.replace('voices-v2-', 'xiyou-all-v4-')
 shell=shell.replace('choices={...saved};try{const d=JSON.parse', "choices={...saved};if(!online)rev='"+rev+"';try{const d=JSON.parse")
 shell=shell.replace(' draw();note(chosen().length?',""" const which=roles.findIndex(r=>r.name===decodeURIComponent(location.hash.slice(1)));if(which>=0)idx=which
 draw();note(chosen().length?""")
 shell=shell.replace("note('已保存到系列工作流，共 '+chosen().length+' 位')", "note(s.warning||'已保存到系列工作流，共 '+chosen().length+' 位')")
 shell=shell.replace('</style>',"""@media(max-width:880px){header .bartext{display:grid;gap:3px}header .bartext small{display:block;font-size:12px;letter-spacing:.4px}header>div{min-height:74px}header h1{font-size:18px;letter-spacing:1px}#progress{width:88px}}</style>""")
 assert 'id="newpage"'  in shell and '@PAYLOAD@' in shell
 save(W/'真假西游记_四人试声.html',tpl.replace('/*DATA*/{}',pack(main)))
 save(W/'真假西游记_角色选声.html',shell.replace('@PAYLOAD@',pack(legacy)))
 print('当前四人',len(bundle),'角色总数',len(legacy['roles']),'确认',len(saved))
if __name__=='__main__':build()
