#!/usr/bin/env python3
"""从定稿、已审造型和选声记录重建五集的只读准备表。无网络、无提交、无授权写入。"""
from pathlib import Path
from collections import defaultdict,Counter
import csv,re,json,io,hashlib,argparse
from cast_registry import js,save,sha
from check_dialogue_sync import verify

S=Path(__file__).resolve().parents[1]
W=S.parent
H=S/'制片管理/五集并行准备'
C=S/'assets/角色库'
L=S/'assets/声线库'
expected={'EP005':('v02',18,2346),'EP008':('v07',23,2688),'EP009':('v03',24,2712),
          'EP011':('v03',31,3300),'EP012':('v02',22,2802)}
def check(test,note):
 if not test:raise ValueError(note)
def table(path):
 with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def outcsv(name,rows):
 buf=io.StringIO(newline=''); w=csv.DictWriter(buf,fieldnames=list(rows[0]))
 w.writeheader();w.writerows(rows);save(H/name,'\ufeff'+buf.getvalue())
def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for data in iter(lambda:f.read(1048576),b''):h.update(data)
 return h.hexdigest()
def build(*,html=True):
 db=js(C/'角色总表.json')
 check(db['voiceRevision']==sha(L/'已确认.json'),'请先刷新人物档案')
 old={t['ep']:t for t in js(H/'既有三集复查.json')['episodes']}
 voices=table(C/'五集对白选声索引.csv')
 actors={a['role']:a for a in db['entries']}
 handoff=table(S/'模板/模块交接验收表.csv')
 modules={r['模块编号']:r['模块'] for r in handoff if r['行别']=='模板'}
 check(len(modules)==13,'岗位模板有变，须先核对分工')
 shots=[];lines=[];episodes=[];flags=[];images=0;movements={}
 lipkeys=(S/'模板/口型与语音验收表.csv').read_text(encoding='utf-8-sig').splitlines()[0].split(',')
 for ep in db['episodes']:
  key=ep['ep']
  if key not in expected:continue
  p=W/ep['dir'];ver,count,frames=expected[key]
  check(ver==ep['source'] and p.name=='v01',key+' 版本错误')
  src=p.parents[1]/'前期'/ver
  sources={}
  for line in (p/'前期源稿.sha256').read_text().splitlines():
   v,f=line.split(None,1);q=p/f
   check(q.resolve().parent==src.resolve() and sha(q)==v,key+' 源稿校验 '+f)
   sources[q.name]=v
  check(set(sources)>={'剧本.md','分镜.md','包装文案.json'},key+' 缺源稿')
  ids=re.findall(r'(?m)^## (SHOT-EP[0-9]+-[0-9]+) ',(src/'分镜.md').read_text())
  sh=table(p/'镜头表.csv'); cues=table(p/'对白与浮窗表.csv')
  check(ids==[s['镜号'] for s in sh] and len(set(ids))==count==len(ids),key+' 播放序与定稿不同')
  check(all(c['镜号'] in ids for c in cues),key+' 对白或画内证据找不到镜号')
  byshot=defaultdict(list)
  for c in cues:byshot[c['镜号']].append(c)
  idx=[x for x in voices if x['集']==key]
  check([(a['镜号'],a['原署名'],a['原句'],a['声源']) for a in idx]==
        [(a['镜号'],a['说话人或界面'],a['原稿'],a['类型']) for a in cues if a['类型'] in ('对白','画外音','画外对白')],key+' 台词索引过期')
  waiting=list(dict.fromkeys(x['角色'] for x in idx if x['声线ID']=='未选'))
  check(all(actors[x['角色']]['art']=='已审' for x in idx),key+' 有角色未通过造型审核')
  entry=dict(集号=key,名称=ep['title']+' · '+p.parents[1].name.split('_',1)[1],定稿版=ver,制作版='v01',
             镜数=count,正戏帧数=frames,对白=len(idx),画外=sum(x['声源']!='对白' for x in idx),待选=waiting,源稿=sources)
  prev={};prices={}
  if key in old:
   o=old[key];prev={s['shot']:s for s in o['shotRecords']}
   check(set(prev)==set(ids),key+' 复查表有缺镜')
   entry.update(历史报价合计=o['quotedCeiling'],直接原片=count-len(o['localCompositeShots']),
                本地合成=o['localCompositeShots'],本轮新增付费授权=False,工作='沿用净片，逐句校音并复验')
  else:
   a=js(p/'制片记录/本批批复.json')
   prices={r['镜号']:r for r in table(p/'费用表.csv') if r['镜号'] in ids}
   check(a['episode']==key and a['artApproved'] and a['budgetApproved'] and a['includesReserve'],key+' 批复有变化')
   for pic in a['artFiles']:
    check(digest(p/pic['path'])==pic['sha256'],key+' 样张有变 '+pic['path']);images+=1
   check(set(prices)==set(ids) and sum(int(t['首拍预算积分']) for t in prices.values())==a['plannedCredits']==
         a['approvedCeiling']-a['reserve'] and a['approvedCeiling']<=1000,key+' 预算拆分有变')
   entry.update(本批封顶=a['approvedCeiling'],首拍估算=a['plannedCredits'],含补拍预留=a['reserve'],
                已确认全部内容=a['contentApproved'],批复含开拍=a['launchApproved'],工作='按本批批复核对，正式提交前逐镜询价')
   if a.get('submitted'):
    entry.update(提交数=a['submitted'],累计报价=a['submittedCredits'],在途=a['inFlight'],工作='核对本轮选片及局部修复')
  post=p/'定声制作'
  summary=post/'复查/终片复验.json'
  if summary.is_file():
   final=js(summary)
   if final.get('技术通过') and final.get('口型实测表就绪'):
    films=list((post/'成片').glob('*.mp4'))
    check(len(films)==1 and digest(films[0])==final['校验'] and digest(films[0].with_suffix('.srt'))==final['字幕校验'],key+' 终验后文件已变，先复验')
    entry.update(工作='定声版已导出，待用户审片',成片=str(films[0].relative_to(W)))
  start=147
  for n,s in enumerate(sh,1):
   sid=s['镜号'];end=int(s['出帧不含'])
   movements[sid]=s['动作过程与方向']
   check(int(s['成片序位'])==n and int(s['入帧含'])==start and end-start==int(s['帧数'])>0,sid+' 帧不连续')
   v=[x for x in idx if x['镜号']==sid]
   tags=[c for c in byshot[sid] if c['类型'] in ('画内证据','浮窗','追踪图','石壁刻字','图标')]
   extra=s.get('首帧隔离和连戏','')
   for x in v:
    role=actors[x['角色']];off=x['声源']!='对白'
    check(x['声线ID']==role.get('voice_id','未选'),sid+' 声线记录有变')
    row=dict.fromkeys(lipkeys,'')
    row.update(镜号=sid,角色=x['原署名'],声线ID=x['声线ID'],发声位置='画外音' if off else '画内',
               原句=x['原句'],镜入帧含=start,镜出帧不含=end,镜长秒=round((end-start)/30,3),
               状态='预排 · 待选声' if not role.get('voice_id') else '预排 · 未实测',
               检查要求='只对实读和字幕，听者不得代说。不填口部帧。' if off else '开口、停顿、闭口、首尾音及字幕逐句对帧。')
    lines.append(row)
   if sid=='SHOT-EP005-007':
    sched=js(p/'制片记录/007_浮窗时序.json')
    check((start,end)==(sched['start'],sched['end']) and [s['frames'] for s in sched['schedule']]==[12,12,12,54,72],sid+' 预排有变')
    extra+=' 三次点击各 12 帧，落锁在镜内 8、20、32 帧。旧版两窗各 54、72 帧，仅供查档。新拍在即梦原段内依次呈现结果。'
   if prev:
    r=prev[sid];f=W/r['cleanClip'];local=sid in entry['本地合成']
    check(r['cleanDecoded'] and f.exists() and digest(f)==r['cleanClipSha256'] and r['cleanFrames']==end-start and
          r['frameStartIncluded']==start and r['frameEndExcluded']==end,sid+' 净片与复查记录不符')
    if not local:check((W/r['preferredDownload']).is_file(),sid+' 缺原片')
    work='复验历史净片与上下镜，不新增合成' if local else '复用原片及净片'
    action='本轮无新增付费授权';path=r['cleanClip'];quote=''
    if local:flags.append(sid)
   else:
    work='核对逐秒分镜批复，再准备和送审图音'
    action='按镜核价，分镜和三项材料确认后按授权拍连续表演和画内证据';quote=prices[sid]['首拍预算积分'];path=''
    if entry.get('提交数'):
     action='已提交，按各镜记录核对状态及选片'
     work='检查原片与实拍时码'
     video=post/'剪辑记录/画面/净画面'/(sid[-3:]+'.mp4')
     note=video.with_suffix('.json')
     if note.is_file() and video.is_file():
      used=js(note)
      check(used['镜号']==sid and used['总帧']==end-start and used['入帧含']==start and used['出帧不含']==end,sid+' 选片时码不符')
      action='已回片，选用 '+prices[sid].get('选用','见费用表')
      path=str(video.relative_to(W))
      work='选完整原段、裁首尾、顺接并复验'
   if v:work+='，核对'+('、'.join(dict.fromkeys(x['角色'] for x in v)))+'的声画'
   if tags:work+='，原速核读画内文字，检查触点和遮挡'
   shots.append(dict(集号=key,前期版=ver,播放序=n,原镜号=sid,镜名=s['镜名'],入帧含=start,出帧不含=end,
       Codex=work,即梦CLI=action,首拍估算积分=quote,已验净片路径=path,首帧及连戏注意=extra,
       声线ID=' / '.join(x['声线ID'] for x in v),发声=' / '.join(x['声源'] for x in v),
       画内证据原文=' / '.join(c['原稿'] for c in tags),工作单=ep['dir']+'/工作单.md'))
   start=end
  check(start==147+frames,key+' 正戏长度有变')
  episodes.append(entry)
 check({e['集号'] for e in episodes}==set(expected) and len(shots)==118 and len(lines)==84,'五集不完整')
 outcsv('逐镜分工.csv',shots)
 # 采用各集独立的成片帧原点，生成预排副本，永不回写实测表。
 for e in episodes:
  key=e['集号'];fn=key+'_声画预排.csv';outcsv(fn,[r for r in lines if r['镜号'].startswith('SHOT-'+key+'-')])
  plan=verify(H/fn,plan=True);check(not plan['failed'] and plan['pending']==plan['count'],key+' 声画预排异常')
 base={'用途':'读表与校对，不提交任务，不批准开拍。预排值不可用作实测。','声线版本':db['voiceRevision'],
       '本批样图':images,'集次':episodes,'分工讨论稿':modules,'单列复验':flags,'镜数':len(shots),'台词':len(lines)}
 save(H/'五集状态.json',json.dumps(base,ensure_ascii=False,indent=2)+'\n')
 todo='、'.join(n for e in episodes for n in e['待选'])
 md=['# 五集制作准备与分工','','[按模块或镜号查分工与验收](../../../真假西游记_职责分工.html)','',
     '[职责与验收讨论稿](../../08_Codex与即梦职责及验收.md)　·　[13 模块模板](../../模板/模块交接验收表.csv)　·　[逐镜分工](逐镜分工.csv)　·　[四人试声](../../../真假西游记_四人试声.html)　·　[人物档案](../../../真假西游记_人物档案.html)','',
     ('待选声　'+todo if todo else '四人声线已记录')+'。选声、内容确认和付费启动分开处理。本页只读，不下单。','',
     '118 镜已按五份定稿的播放顺序核对。84 句中的 '+str(sum(e['画外'] for e in episodes))+' 句为画外声，画内听者不得跟读。各集时码独立，以含片头成片第 0 帧为基准，30 帧每秒，区间含入帧、不含出帧。实测栏留空。','',
     '| 剧集与预排表 | 版本 | 镜数 | 台词 | 待选声 | 本批工作 | 积分口径 |','|---|---|---:|---:|---|---|---|']
 for e in episodes:
  finance=('本批 '+str(e['首拍估算'])+' + 预留 '+str(e['含补拍预留'])+' = 封顶 '+str(e['本批封顶'])) if '本批封顶' in e else '历史报价 '+str(e['历史报价合计'])+'，实扣待核'
  if '累计报价' in e:finance='累计报价 '+str(e['累计报价'])+' / '+str(e['本批封顶'])+'，在途 '+str(e['在途'])+'，实扣待核'
  md.append('| ['+e['名称']+']('+e['集号']+'_声画预排.csv) | '+e['定稿版']+' | '+str(e['镜数'])+' | '+str(e['对白'])+' | '+('、'.join(e['待选']) or '无')+' | '+e['工作']+' | '+finance+' |')
 md+=['','## 谁接手','',
   '1. 主会话核对当前批复、参考输入、报价和在途记录。第三回与第四十回的 648、804 分各含补拍预留，不能跨集挪用。此前三集的历史报价不计入本批，也不能转为新授权。',
   '2. 即梦按已批镜头做走位、表情、手部与嘴部表演。第三回 007 镜先做完整三次点击和三次落锁，在原段内清晰交代结果。旧版[两窗时序](../../../剧集/第三回_地府注销校园贷/制作/v01/制片记录/007_浮窗时序.md)只供追溯。第四十回只用红孩儿二稿，按镜隔离造型与特效。',
   '3. Codex 保留[前三集已有净片](既有三集复查.md)，单独复验 '+'、'.join(flags)+' 的本地合成和相邻镜。按已选声线逐句对齐，统一处理对白字幕、音效、包装和最终复验。',
   '4. 对照原句查看开口、停顿、收口和字幕。起止任一项绝对偏差超过 2 帧进入复查。声线串角、错嘴、漏词、乱码和抢跑都须返修。缺少关键表演才评估同镜补拍。','',
   '这里的预排和逐镜分工是可重建索引。各集实测值、修复证据、实际账目只写到相应制作版本，不写入本页或前期文件。']
 if (H/'五集交付.md').is_file():
  md[2:2]=['[五集成片、字幕、费用与验片说明](五集交付.md)　·　[并行制片与复验](../../09_并行制片与复验.md)','']
 save(H/'五集准备.md','\n'.join(md)+'\n')
 if not html:
  print('已核对',len(episodes),'集',len(shots),'镜',len(lines),'句',images,'张批复图。待选',todo or '无','。已跳过网页。')
  return
 template=(S/'模板/职责分工页.html').read_text()
 data=dict(table=handoff,eps=episodes,shots=shots,details=movements,lines=lines,flags=flags)
 check(template.count('/*PRODUCTION*/{}')==1,'职责分工页模板有变')
 save(W/'真假西游记_职责分工.html',template.replace('/*PRODUCTION*/{}',json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')))
 print('已核对',len(episodes),'集',len(shots),'镜',len(lines),'句',images,'张批复图。待选',todo or '无')
if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('--no-html',action='store_true',help='只刷新 Markdown、CSV 和 JSON，不重建网页')
 build(html=not ap.parse_args().no_html)
