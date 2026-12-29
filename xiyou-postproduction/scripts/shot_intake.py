#!/usr/bin/env python3
"""解析已定稿的逐镜分镜。只在指定制作版本内写入预排表，不发网络请求。"""
from pathlib import Path
from decimal import Decimal as D
import csv,json,hashlib,re,sys,math,argparse
from check_dialogue_sync import REVIEW_FIELDS
SK=Path(__file__).resolve().parents[1]
NEG='严禁汉字、数字、字母、其他文字、伪字乱码、字幕、印章字、水印、商标、可读网址、可扫二维码、条形码、UI、对话框、伪造浮窗。无马赛克、人工糊块、双面亮屏、手指穿屏、多指、粘连、反脚、肢体穿插或镜像翻转。'
PLATE='沿用原持机方向。可见正面保留清晰无字屏、边框和自然反光，背面只见实体机壳。手指自然遮住接触处，界面由后期跟踪合成。'

WAITING='待用户确认重要帧、人物形象、声音及核对本批费用，未提交动画'
LEGACY_WAITING='待造型与分集费用确认，未提交动画'

def plate_text(text):
 # 只处理旧模板中给手机留底的指示，保留原稿、机位和背景景深。
 chunks=re.split(r'([，。；！\n])',text)
 for i,chunk in enumerate(chunks):
  if re.search(r'手机|屏面|屏幕',chunk):
   chunks[i]=re.sub(r'(?:模糊|虚焦)(?:抽象)?(?:色块(?:光晕)?|界面的光晕色块)', '清晰无字底色',chunk)
 return ''.join(chunks)

def first_prompt(frame,forbid):
 plate='\n'+PLATE if re.search(r'手机|屏面',frame) and not re.search(r'(?:无|不出现|不许出现)手机',frame) else ''
 return plate_text(frame)+plate+'\n负向约束。'+NEG+(' 首帧禁入。'+plate_text(forbid) if forbid else '')
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def rj(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def readtab(p):
 with p.open(encoding='utf-8-sig',newline='') as fp:return list(csv.DictReader(fp))
def tab(p,rows):
 with p.open('w',encoding='utf-8-sig',newline='') as fp:
  w=csv.DictWriter(fp,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def tm(s):
 m,t=s.split(':');return int(m)*60000+int(D(t)*1000)
def subparts(text,limit=14):
 # 原文及所有标点保留。用最少条数，再优先在停顿处分屏。
 n=len(text);dp=[(10**8,[]) for _ in range(n)]+[(0,[])]
 for i in range(n-1,-1,-1):
  for j in range(i+1,min(n,i+limit)+1):
   if j<n and (text[j] in '。，！？…—、”！：' or text[j-1] in '“‘' or text[j-1] in '一二三四五六七八九十百千万零' and text[j] in '一二三四五六七八九十百千万零号两'):continue
   score=dp[j][0]+5+(0 if text[j-1] in '，。！？…—、' or j==n else 9)+(.08*(j-i-10)**2)+(10 if j-i<4 else 0)
   if score<dp[i][0]:dp[i]=(score,[text[i:j]]+dp[j][1])
 assert ''.join(dp[0][1])==text
 return dp[0][1]
def parse(src):
 s=(src/'分镜.md').read_text(encoding='utf-8-sig')
 a=(src/'剧本.md').read_text(encoding='utf-8-sig')
 h=list(re.finditer(r'^## (SHOT-EP\d+-\d+) · (.+)$',s,re.M));rows=[];seen=set()
 for i,m in enumerate(h):
  sid,title=m.groups();assert sid not in seen,sid;seen.add(sid)
  block=s[m.end():].split('\n## ',1)[0]
  ln=s.count('\n',0,m.start())+1
  q=dict(re.findall(r'^- ([^：\n]+)：([^\n]+)',block,re.M))
  d,t1,t2=re.fullmatch(r'([\d.]+)s（成片 ([\d:.]+)—([\d:.]+)）',q['时长']).groups()
  start,end=tm(t1),tm(t2)
  assert end-start==D(d)*1000 and (start*30)%1000==0 and (end*30)%1000==0 and (not rows or start==rows[-1]['end']),sid
  ff=re.search(r'### 首帧提示词\s*\n> (.+)',block)[1]
  v=q['声音'];z=re.search(r'(\[OS\] )?([\u4e00-\u9fff]+)（([^）]+)）：“(.*?)”',v)
  actor=act=line='';off=False
  if z:
   flag,actor,act,line=z.groups();off=bool(flag)
   assert line in a, f'{sid} 对白在剧本中未找到原句'
  else:assert '无对白' in v,sid
  fx=[p.strip('； ') for p in re.findall(r'\[SFX\] (.*?)(?=\[OS\]|[\u4e00-\u9fff]+（[^）]+）：“|$)',v) if p]
  if not z and not fx:fx=[v]
  rows.append(dict(id=sid,order=i+1,title=title,line_no=ln,frame=ff,src=q,start=start,end=end,d=d,actor=actor,act=act,line=line,off=off,fx=fx,popups=[]))
 assert rows and len(rows)==len(seen)
 for sid,cell,style in re.findall(r'^\| .(SHOT-EP\d+-\d+). \| (.*?) \| (.*?) \|',s.split('### 4. 后期分层叠字清单')[-1],re.M):
  row=next(x for x in rows if x['id']==sid)
  for ix,phrase in enumerate(re.findall(r'\x60([^\x60]+)\x60',cell)):
   assert phrase in row['src']['画面文字'] and phrase in a,(sid,phrase)
   row['popups'].append(dict(text=phrase,style=style,cell=cell,index=ix+1))
 for r in rows:assert bool(r['popups'])==bool(r['src'].get('画面文字')),r['id']
 return rows
def protect(root):
 # 整组预检先于任何写入。半填的实测记录与已提交的费用行同样要保留。
 checks=[
  ('口型与语音验收表.csv','状态','待动画与混音','口部首帧 口部结束帧不含 首音毫秒 尾音毫秒不含 字幕入毫秒 字幕出毫秒不含 音轨声线ID 逐字复听 唇形与停顿 听者未代说 输出复验 '+' '.join(REVIEW_FIELDS)),
  ('对白与浮窗表.csv','状态','预排，未拍摄','实际听到或显示内容 入点毫秒 出点毫秒 音轨文件 字幕条号 改后复核'),
  ('镜头表.csv','执行状态',WAITING,'屏幕与纸面复验')]
 for fname,field,blank,cols in checks:
  path=root/fname
  if not path.exists():continue
  for row in readtab(path):
   allowed=(blank,LEGACY_WAITING) if fname=='镜头表.csv' else (blank,)
   if row.get(field) not in allowed or any(str(row.get(k,'')).strip() for k in cols.split()):
    raise ValueError(f"{fname} {row.get('镜号','')} 已有实测或操作记录，不能重建覆盖")
 ledger=root/'费用表.csv'
 if ledger.exists():
  for x in readtab(ledger):
   if x.get('镜号','').startswith('SHOT-') and (x.get('本批授权范围')!='未授权' or x.get('当前状态')!='未提交' or x.get('任务标识') or any(x.get(k,'') not in ('','0','0.0') for k in ('在途积分','实际扣费积分','已核实退款积分'))):
    raise ValueError(f"费用表已有投产记录，不能作为第一阶段预排覆盖 {x['镜号']}")
def run(dest,conf):
 root=dest.resolve()
 assert root.parent.name=='制作' and root.name.startswith('v')
 protect(root)
 cfg=rj(conf);src=root.parents[1]/'前期'/cfg['pre'];rows=parse(src)
 assert [x['id'] for x in rows]==cfg['order']
 assert rows[0]['start']==4900 and rows[-1]['end']==cfg['totalMs']-13000
 vc=rj(SK/'assets/声线库/已确认.json')['roles']
 pathconf=cfg['assets'];qdir=root/'制片记录';qdir.mkdir(exist_ok=True)
 duration=cfg['totalMs'];shotout=[];voices=[];sync=[];isolate=[];firsts=[]
 if (qdir/'试读复核/结果.json').exists():
  reports={x['shot']:x for x in rj(qdir/'试读复核/结果.json')}
 else:reports={}
 costs={x['镜号']:x for x in readtab(root/'费用表.csv') if x['镜号'].startswith('SHOT-')}
 original=(src/'分镜.md').read_text()
 for i,r in enumerate(rows):
  sid=r['id'];q=r['src'];n=sid[-3:];setup=cfg['plan'][n]
  st,en=r['start'],r['end'];actor=r['actor'];code=cfg.get('alias',{}).get(actor,actor)
  profile=vc.get(code,{})
  vid=profile.get('id','待选') if actor else ''
  if profile: assert profile.get('confirmed') is True
  initial=setup['first'];late=setup['late'];forbid=plate_text(setup['avoid'])
  assert not (set(initial)&set(late)),sid
  for x in initial+late:
   assert (root/pathconf[x]).is_file(),(sid,x,pathconf[x])
   assert '未采用' not in pathconf[x]
  first=' | '.join(pathconf[x] for x in initial);later=' | '.join(pathconf[x] for x in late)
  if '首帧勿' in q['输入参考图']:assert forbid,sid
  assert len(initial)<=9
  limit=costs[sid];assert int(limit['播放序'])==r['order'] and int(limit['交付帧数'])==(en-st)*30//1000
  prompt=first_prompt(r['frame'],forbid)
  cross=rows[i+1]['id']+' '+rows[i+1]['src']['起点'] if i+1<len(rows) else '包装/outro.mp4 第 0 帧，进入西游真经'
  shotout.append({'镜号':sid,'成片序位':r['order'],'场次':q['来源'].split('「')[0],'镜名':r['title'],'本镜目的':q['目的'],'目标秒数':r['d'],'成片时码含片头':q['时长'].split('成片 ')[1][:-1],'入帧含':st*30//1000,'出帧不含':en*30//1000,'帧数':(en-st)*30//1000,'计划生成秒':limit['计划生成秒'],'首拍预算积分':limit['首拍预算积分'],'原构图与机位':q['景别/机位'],'运镜原文':q['运镜'],'持物和站位':q['出场设定'],'开镜状态':q['起点'],'动作过程与方向':q['动作'],'落幅状态':q['终点'],'下镜承接':cross,'首帧准用参考':first,'动作后段或后期独立参考':later,'首帧隔离和连戏':forbid,'配音与音效':q['声音'],'声线ID':vid,'画面文字仅后期':q.get('画面文字',''),'首帧提示词原文':r['frame'],'负向约束':NEG,'参考指令原文':q['输入参考图'],'来源原文':q['来源'],'分镜行号':r['line_no'],'版次':root.name,'执行状态':WAITING})
  shotout[-1].update({'屏幕与纸面复验':''})
  isolate.append({'镜号':sid,'播放序':i+1,'首帧参考白名单':first,'首帧禁入与连戏要求':forbid,'后段参考另存':later,'分镜原注':q['输入参考图'],'负向提示词':NEG})
  firsts.append(dict(shot=sid,order=i+1,first=[pathconf[x] for x in initial],first_prompt=prompt,negative=NEG))
  r.update(first=initial,late=late,guard=forbid,voice_id=vid)
  def cue(kind,who,txt,stage,layer,layout='',parts='',note='',ref='',roleid=''):
   voices.append({'镜号':sid,'成片序位':i+1,'成片版次':root.name,'类型':kind,'说话人或界面':who,'原稿':txt,'实际听到或显示内容':'','镜入毫秒含':st,'镜出毫秒不含':en,'入点毫秒':'','出点毫秒':'','声线ID':roleid,'音轨文件':'','重要发音或数字':cfg['reading'].get(n,'') if roleid else '','位置及遮挡':layout,'开口与收声检查':note,'字幕条号':'','改后复核':'','镜内次序或触发点':stage,'声画原指令':ref,'候选单行断句（依次切换）':parts,'分镜行号':r['line_no'],'状态':'预排，未拍摄','拟分层':layer})
  for x in r['fx']:cue('音效','SFX',x,'跟画面动作和反应点','FX','无对白字幕',ref=q['声音'])
  if actor:
   single=cfg.get('parts',{}).get(n) or subparts(r['line'])
   assert ''.join(single)==r['line'] and all('\n' not in s for s in single)
   r['parts']=single
   vis='画外音' if r['off'] else '画内'
   check='画外音不带动听者嘴部。核对身份、实读及每次字幕换条' if r['off'] else '连听辨声，放大核首音、句中开合、停顿再起、收口尾音及每次字幕换条'
   cue('画外音' if r['off'] else '对白',actor,r['line'],r['act'],'DX-OS + SUB' if r['off'] else 'DX + SUB','底栏单行，断句顺次切换',' / '.join(single),check,q['声音'],vid)
   trial=reports.get(sid,{})
   sync.append({'镜号':sid,'角色':actor,'声线ID':vid,'发声位置':vis,'原句':r['line'],'镜入帧含':st*30//1000,'镜出帧不含':en*30//1000,'镜长秒':r['d'],'试读有声秒':trial.get('active',''),'试读备注':trial.get('note','待试读' if not profile else '待核对'),'口部首帧':'','口部结束帧不含':'','首音毫秒':'','尾音毫秒不含':'','字幕入毫秒':'','字幕出毫秒不含':'','音轨声线ID':'','逐字复听':'','唇形与停顿':'','听者未代说':'','输出复验':'','状态':'待动画与混音','检查要求':check})
   sync[-1].update(dict.fromkeys(REVIEW_FIELDS,''))
  for x in r['popups']:
   cue('浮窗','第'+str(x['index'])+'拍',x['text'],cfg['events'][n][x['index']-1],'UI 独立图层',x['style'],ref=x['cell']+' ▸ '+q['画面文字'])
 assert len(sync)==cfg['nlines'] and sum(len(r['popups']) for r in rows)==cfg['npop']
 tab(root/'镜头表.csv',shotout);tab(root/'对白与浮窗表.csv',voices);tab(root/'首帧隔离表.csv',isolate)
 syncout=root/'口型与语音验收表.csv'
 tab(syncout,sync)
 for name,content in [('镜头预排',rows),('首帧独立配方',firsts)]:
  (qdir/(name+'.json')).write_text(json.dumps(content,ensure_ascii=False,indent=2)+'\n')
 print(root.parent.parent.name,len(rows),'镜',len(sync),'对白',cfg['npop'],'浮窗',duration*30//1000,'帧')
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('version',type=Path);p.add_argument('--config',type=Path)
 o=p.parse_args();run(o.version,o.config or o.version/'制片记录/建单配置.json')
