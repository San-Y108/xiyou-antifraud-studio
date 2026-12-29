#!/usr/bin/env python3
"""重建五集人物卡及本地检索页。零网络，不改前期、不写选声决定。"""
from pathlib import Path
import argparse,csv,json,hashlib,os,html,tempfile,shutil,sys
S=Path(__file__).resolve().parents[1]
W=S.parent
D=S/'assets/角色库'
L=S/'assets/声线库'
def js(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,t):
 p.parent.mkdir(exist_ok=True,parents=True)
 with tempfile.NamedTemporaryFile('w',dir=p.parent,delete=False,encoding='utf-8') as f:f.write(t)
 os.replace(f.name,p)
def build(*,html=True):
 src=js(D/'登记.json')
 v=js(L/'已确认.json')['roles'];cat=js(L/'当期候选.json')['roles']
 names={}
 for t in src['entries']:
  for n in [t['role']]+t['alias']:
   if names.setdefault(n,t['role'])!=t['role']:raise ValueError('别名重叠，须明确角色 '+n)
 assert len(set(t['id'] for t in src['entries']))==len(src['entries'])
 assert not set(v)-set(names),'新确认角色需建档'
 lines=[];entries=src['entries'];eps={z['ep']:z for z in src['episodes']}
 for e in eps.values():
  table=W/e['dir']/'对白与浮窗表.csv'
  adopted=W/e['dir']/'定声制作/配音记录/采用索引.json'
  proof=W/e['dir']/'定声制作/复查/终片复验.json'
  ok=proof.is_file() and js(proof).get('口型实测表就绪') and js(proof).get('技术通过')
  used={(x['shot'],x['role'],x['original_text'],x['voice_id']) for x in js(adopted).values()} if ok and adopted.is_file() else set()
  with table.open(encoding='utf-8-sig') as f:
   for a in csv.DictReader(f):
    if a['类型'] not in ('对白','画外音','画外对白'):continue
    person=names[a['说话人或界面']];voice=v.get(person,{})
    status='成片已采用并复核' if (a['镜号'],person,a['原稿'],voice.get('id')) in used else ('已选，成片仍需复核' if voice else '待选')
    lines.append({'集':e['ep'],'镜号':a['镜号'],'声源':a['类型'],'角色':person,'原署名':a['说话人或界面'],'原句':a['原稿'],'声线ID':voice.get('id','未选'),'状态':status,'制片表':str(table.relative_to(W))})
 for a in entries:
  name=a['role'];voice=v.get(name);a['voicestatus']='无台词' if a.get('sfx') else '已选' if voice else '待选'
  a['lines']=[z for z in lines if z['角色']==name]
  a['samples']=[]
  if a.get('artRecord'):
   # 原机始终核对原件。跨设备只恢复既往角色的造型状态，不还原开拍与费用授权。
   origin=W/a['artRecord']
   record=js(origin) if origin.exists() else js(D/'造型确认摘要.json')['records'][a['artRecord']]
   if not record.get('artApproved') or record['episode'] not in a['appears']:
    raise ValueError('造型确认与登记不符 '+name)
  for z in a.get('inspect',[]):
   if not (W/z['path']).is_file():raise FileNotFoundError(z['path'])
  if name in cat and all(c.get('id','').startswith('试声04-') for c in cat[name].values()):
   a['auditionPage']='真假西游记_四人试声.html#'+a['id']
   a['options']=[]
   for c in cat[name].values():
    clips=[]
    for index,part in enumerate([c['reference']]+c['samples']):
     p=L/part['path']
     if sha(p)!=part['sha256']:raise ValueError('试声音频已变动 '+name+' '+c['code'])
     if index and (part['shot'],part['text']) not in {(t['镜号'],t['原句']) for t in a['lines']}:
      raise ValueError('试读与定稿不符 '+part['shot'])
     clips.append(dict(path=str(p.relative_to(W)),sha256=part['sha256'],text=part['text'],
                       shot=part.get('shot'),emotion=part.get('emotion','定音参考')))
    a['options'].append(dict(id=c['id'],code=c['code'],description=c['description'],
                   actingNote=c['actingNote'],reference=clips[0],samples=clips[1:]))
  if voice:
   assert voice['confirmed'] is True and all(voice.get(k)==value for k,value in cat[name][voice['code']].items()),name
   assert all((L/p['path']).is_file() and sha(L/p['path'])==p['sha256'] for p in ([voice['reference']] if 'reference' in voice else [])+voice['samples'])
   a.update(voice_id=voice['id'],description=voice['description'],code=voice['code'],model=voice['model'],pitch=voice['pitch'],params=voice['settings'],confirmedAt=voice['confirmedAt'],voicefile=str((L/'已确认.json').relative_to(W)))
   if voice.get('reference'):a['reference']=dict(voice['reference'],path=str((L/voice['reference']['path']).relative_to(W)))
   if voice.get('mix'):a['mix']=voice['mix']
   for sm in voice['samples']:
    a['samples'].append(dict(path=str((L/sm['path']).relative_to(W)),sha256=sm['sha256'],text=sm['text'],emotion=sm.get('emotion','试听')))
  for pic in a['images']:
   f=W/pic['path'];assert f.is_file() and '未采用' not in str(f),f
   pic['sha256']=sha(f)
   if pic.get('approvedSha256') and pic['approvedSha256']!=pic['sha256']:
    raise ValueError('造型图与已审版本不符 '+pic['path'])
  if 'audition' in a:assert (W/a['audition']).is_file()
  a['roleDir']=str((D/(a['id']+'_'+name)).relative_to(W))
 output={'project':src['project'],'episodes':src['episodes'],'voiceRevision':sha(L/'已确认.json'),'description':'所有 path 均以桌面共享工作区为根。造型、配音、动画授权分别记录。组合图只作识别。','entries':entries}
 for a in entries:
  name=a['role'];file=W/a['roleDir']
  def link(x):return os.path.relpath(W/x,file)
  title=a['voicestatus']+(' · '+a['code']+' '+a['description'] if a.get('code') else '')
  episode_titles='、'.join(eps[e]['title'] for e in a['appears']) or a.get('group','')
  data=[f"# {name}　{a['id']}",'',f"造型 {a['art']}　｜　声线 {title}",'',a['look'],'',a['direct'],'','适用集次　'+episode_titles,'','## 造型版本','']
  if (D/'成片基准.json').exists(): data[2:2]=['[打开本角色的制作素材](复用.md)　·　[返回全角色清单](../复用清单.md)','']
  for im in a['images']:data+=['- ['+im['purpose']+']('+link(im['path'])+')']
  for im in a.get('inspect',[]):data+=['- ['+im['label']+']('+link(im['path'])+')']
  if a.get('artRecord'):
   excerpt=D/'造型确认摘要.json'
   if excerpt.exists() and a['artRecord'] in js(excerpt)['records']:
    data+=['','[造型确认摘要]('+link(excerpt.relative_to(W))+')　·　原机批复见 `'+a['artRecord']+'`']
   else:data+=['','[造型批复]('+link(a['artRecord'])+')']
  if a.get('options'):
   data+=['','## 同句试声','', '下方可逐条试听 A、B、C 三版。正式选声以确认记录为准。','']
   for option in a['options']:
    data.append('- '+option['code']+'　'+option['description']+'　'+' · '.join('['+z['emotion']+']('+link(z['path'])+')' for z in option['samples']))
  if a['samples']:
   data+=['','## 固定声线','',f"[{a['voice_id']}]({link(a['voicefile'])})　{a['model']}　音高调整 {a['pitch']:+g} 半音",'',a.get('mix','参考干声与哈希见本卡 JSON'),'']
   data+=['- ['+s['emotion']+']('+link(s['path'])+')　'+s['text'] for s in a['samples']]
  if 'audition' in a:data+=['','[第七十三回对照样音]('+link(a['audition'])+')']
  if a['lines']:data+=['','## 对白镜号','']+[f"- {l['镜号']}　{l['声源']}　{l['原句']}" for l in a['lines']]
  save(file/'档案.md','\n'.join(data)+'\n');save(file/'档案.json',json.dumps(a,ensure_ascii=False,indent=2)+'\n')
 save(D/'角色总表.json',json.dumps(output,ensure_ascii=False,indent=2)+'\n')
 with (D/'五集对白选声索引.csv').open('w',encoding='utf-8-sig',newline='') as f:
  wr=csv.DictWriter(f,fieldnames=list(lines[0]));wr.writeheader();wr.writerows(lines)
 if (D/'成片基准.json').exists() and (S/'scripts/cast_reuse.py').exists():
  from cast_reuse import sync
  sync(output)
 if html:
  template=(S/'模板/人物档案页.html').read_text()
  save(W/'真假西游记_人物档案.html',template.replace('/*CAST_DATA*/[]',json.dumps(output,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')))
 print('档案',len(entries),'已选',len(v),'试音',sum(len(t['samples']) for t in entries),'五集对白索引',len(lines),'未选句数',sum(t['声线ID']=='未选' for t in lines))
if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('--no-html',action='store_true',help='只更新制片档案与素材，不重建网页')
 build(html=not ap.parse_args().no_html)
