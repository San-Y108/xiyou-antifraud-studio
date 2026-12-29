#!/usr/bin/env python3
"""校验已标注的发音与口型边界。不从画面猜测张嘴，也不把空表当实测结果。"""
from pathlib import Path
from fractions import Fraction as F
import argparse,csv,json,re,sys
ROOT=Path(__file__).resolve().parents[1]
YES={'是','通过','合格'}
REVIEW_FIELDS=('声线与形象复听','句中口部复查帧','换条首音毫秒')

def subtitle_cuts(path):
 """SRT 为含片头的最终时基。保留每条的实际入点，不能只比整句两端。"""
 def ms(tc):
  h,m,s,t=map(int,re.split('[:,]',tc))
  return ((h*60+m)*60+s)*1000+t
 cues=[]
 for seq,block in enumerate(re.split(r'\n[ \t]*\n+',path.read_text(encoding='utf-8-sig').strip()),1):
  lines=block.splitlines()
  if len(lines)!=3 or lines[0].strip()!=str(seq) or not lines[2].strip():
   raise ValueError(f'SRT 第 {seq} 条须为单行对白')
  t=r'(\d{2,}:[0-5]\d:[0-5]\d,\d{3})'
  match=re.fullmatch(t+r'\s+-->\s+'+t,lines[1].strip())
  if not match:raise ValueError(f'SRT 第 {seq} 条时间格式异常')
  a,b=map(ms,match.groups())
  if a>=b or (cues and a<cues[-1][1]):raise ValueError(f'SRT 第 {seq} 条重叠或无时长')
  cues.append((a,b,lines[2].strip()))
 return cues

def points(cell):
 return [F(x) for x in re.split(r'[,，、\s]+',cell.strip())] if cell.strip() else []

def check_inside(r,cues,fps,limit,errors,pending,skew):
 """复核看片标注。口部点由审片者实看，声音点从实读取得，不能由字幕反推。"""
 if r.get('声线与形象复听','').strip() not in YES:
  (errors if r.get('声线与形象复听','').strip() else pending).append('声线与形象复听')
 try:
  lips=points(r.get('句中口部复查帧',''))
  actual=points(r.get('换条首音毫秒',''))
  if r['发声位置']=='画内':
   if not lips:pending.append('缺句中口部复查帧')
   elif r['口部首帧'] and r['口部结束帧不含']:
    if lips!=sorted(set(lips)) or any(f.denominator!=1 or not int(r['口部首帧'])<f<int(r['口部结束帧不含']) for f in lips):
     errors.append('句中复查帧须在实际口部区间内且递增')
  elif lips:errors.append('画外音不填句中口部帧')
  if cues is None:
   pending.append('未对照同版 SRT')
   return
  if not (r['字幕入毫秒'] and r['字幕出毫秒不含']):return
  start,end=F(r['字幕入毫秒']),F(r['字幕出毫秒不含'])
  parts=[(a,b,t) for a,b,t in cues if a>=start-F(1,2) and b<=end+F(1,2)]
  if not parts or abs(parts[0][0]-start)>F(1,2) or abs(parts[-1][1]-end)>F(1,2):
   errors.append('实测字幕边界与 SRT 不符')
   return
  norm=lambda t: re.sub(r'[\s，。！？、：；…“”‘’「」《》,.!?:;—]','',t)
  if norm(''.join(t for _,_,t in parts))!=norm(r['原句']):errors.append('SRT 拼回原句不符')
  if len(actual)<len(parts)-1:pending.append('缺换条处实读首音')
  if len(actual)>len(parts)-1 or actual!=sorted(set(actual)) or any(not start<m<end for m in actual):
   errors.append('换条首音数量、顺序或范围错误')
  for j,((ts,_,_),heard) in enumerate(zip(parts[1:],actual),2):
   delta=(ts-heard)*fps/1000
   skew[f'第{j}条入']=round(float(delta),3)
   if abs(delta)>limit:errors.append(f'第{j}条字幕相对实读偏差 {float(delta):+.2f} 帧')
 except (ValueError,ZeroDivisionError,TypeError):
  errors.append('句中复查帧或换条毫秒格式错误')

def readcsv(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def verify(path,fps=30,limit=2,plan=False,srt=None):
 rows=readcsv(path);cast=json.loads((ROOT/'assets/声线库/已确认.json').read_text())['roles']
 enhanced=bool(rows and any(k in rows[0] for k in REVIEW_FIELDS))
 cues=subtitle_cuts(srt) if srt is not None else None
 aliases={n:r['role'] for r in json.loads((ROOT/'assets/角色库/登记.json').read_text())['entries'] for n in [r['role']]+r['alias']}
 report=[];previous=0;seen=set()
 baseline=path.parent/'对白与浮窗表.csv'
 if baseline.exists():
  master=[(a['镜号'],a['说话人或界面'],a['原稿'],a['类型']) for a in readcsv(baseline) if a['类型'] in ('对白','画外对白','画外音')]
  if [(r['镜号'],r['角色'],r['原句'],'画外音' if r['发声位置']=='画外音' else '对白') for r in rows]!=[(s,w,t,'画外音' if '画外' in typ else '对白') for s,w,t,typ in master]:
   raise ValueError('原句、说话人、画外标记或播放顺序与对白表不符')
 for r in rows:
  sid=r['镜号'];name=aliases.get(r['角色'],r['角色']);errors=[];pending=[];skew={}
  who=cast.get(name,{});id=who.get('id') if who.get('confirmed') is True else None
  if not id:pending.append('未选声')
  elif r['声线ID']!=id:errors.append('计划声线与最新选声不符')
  s,e=int(r['镜入帧含']),int(r['镜出帧不含']);on=r['发声位置']=='画内'
  if e<=s or s<previous or not r['原句'].strip() or r['发声位置'] not in ('画外音','画内'):errors.append('时序或发声位置异常')
  if (sid,name,r['原句']) in seen:errors.append('句子重复登记，核对序号')
  seen.add((sid,name,r['原句']));previous=s
  if not r['音轨声线ID']:pending.append('缺音轨声线ID')
  elif (id or r['声线ID'])!=r['音轨声线ID']:errors.append('音轨声线有变')
  need=['首音毫秒','尾音毫秒不含','字幕入毫秒','字幕出毫秒不含']
  lips=['口部首帧','口部结束帧不含']
  if on:need+=lips
  elif any(r[x] for x in lips):errors.append('画外音错误绑定口型')
  if not all(r[k].strip() for k in need):pending.append('未提交全部实测边界')
  else:
   try:
    a,b,c,d=[F(r[k])*fps/1000 for k in need[:4]]
    if not (s<=a<b<=e and s<=c<d<=e):errors.append('声音或字幕超镜，需核对前后镜')
    pairs={'字幕入':c-a,'字幕出':d-b}
    if on:
     i,j=[int(r[k]) for k in lips]
     if not s<=i<j<=e:errors.append('口部帧范围错误')
     pairs.update(开口=i-a,收口=j-b)
    for k,v in pairs.items():
     skew[k]=round(float(v),3)
     if abs(v)>limit:errors.append(f'{k}偏差 {skew[k]:+g} 帧')
   except (ValueError,ZeroDivisionError):errors.append('时码格式错误')
  for k in ['逐字复听','听者未代说','输出复验']+(['唇形与停顿'] if on else []):
   if r[k].strip() not in YES:(pending if not r[k].strip() else errors).append(k)
  if enhanced or srt is not None:
   check_inside(r,cues,fps,limit,errors,pending,skew)
  report.append({'shot':sid,'role':name,'offscreen':not on,'delta_frames':skew,'issues':errors,'pending':pending})
 return {'mode':'预排检查' if plan else '成片标注检查','fps':fps,'thresholdFrames':limit,'count':len(rows),'failed':sum(bool(r['issues']) for r in report),'pending':sum(bool(r['pending']) for r in report),'complete':bool(rows) and not plan and all(not r['issues'] and not r['pending'] for r in report),'rows':report}
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('table',type=Path);p.add_argument('--plan',action='store_true');p.add_argument('--fps',type=int,default=30);p.add_argument('--limit-frames',type=int,default=2);p.add_argument('--report',type=Path)
 p.add_argument('--srt',type=Path,help='新版实测表用同版 SRT 逐条比对句内换条')
 a=p.parse_args();assert a.fps>0 and a.limit_frames>=0
 try:result=verify(a.table,a.fps,a.limit_frames,a.plan,a.srt)
 except (OSError,ValueError,KeyError) as exc:p.error(str(exc))
 if a.report:
  if '前期' in a.report.resolve().parts or a.report.resolve()==a.table.resolve() or a.report.suffix!='.json':p.error('仅写入非源稿的独立报告 JSON')
  try:
   with a.report.open('x',encoding='utf-8') as out:out.write(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
  except FileExistsError:p.error('报告已存在，请另存新路径，保留上版复核证据')
 print(json.dumps({k:v for k,v in result.items() if k!='rows'},ensure_ascii=False))
 sys.exit(0 if result['complete'] or a.plan and not result['failed'] and result['count'] else 2)
