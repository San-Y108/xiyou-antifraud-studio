#!/usr/bin/env python3
"""校验已标注的发音与口型边界。不从画面猜测张嘴，也不把空表当实测结果。"""
from pathlib import Path
from fractions import Fraction as F
import argparse,csv,json,sys
ROOT=Path(__file__).resolve().parents[1]
YES={'是','通过','合格'}
def readcsv(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def verify(path,fps=30,limit=2,plan=False):
 rows=readcsv(path);cast=json.loads((ROOT/'assets/声线库/已确认.json').read_text())['roles']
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
  if (sid,r['原句']) in seen:errors.append('句子重复登记，核对序号')
  seen.add((sid,r['原句']));previous=s
  if not r['音轨声线ID']:pending.append('缺音轨声线ID')
  elif id!=r['音轨声线ID']:errors.append('音轨声线有变')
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
  report.append({'shot':sid,'role':name,'offscreen':not on,'delta_frames':skew,'issues':errors,'pending':pending})
 return {'mode':'预排检查' if plan else '成片标注检查','fps':fps,'thresholdFrames':limit,'count':len(rows),'failed':sum(bool(r['issues']) for r in report),'pending':sum(bool(r['pending']) for r in report),'complete':bool(rows) and not plan and all(not r['issues'] and not r['pending'] for r in report),'rows':report}
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('table',type=Path);p.add_argument('--plan',action='store_true');p.add_argument('--fps',type=int,default=30);p.add_argument('--limit-frames',type=int,default=2);p.add_argument('--report',type=Path)
 a=p.parse_args();assert a.fps>0 and a.limit_frames>=0;result=verify(a.table,a.fps,a.limit_frames,a.plan)
 if a.report:
  if '前期' in a.report.resolve().parts or a.report.resolve()==a.table.resolve() or a.report.suffix!='.json':p.error('仅写入非源稿的独立报告 JSON')
  a.report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps({k:v for k,v in result.items() if k!='rows'},ensure_ascii=False))
 sys.exit(0 if result['complete'] or a.plan and not result['failed'] and result['count'] else 2)
