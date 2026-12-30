#!/usr/bin/env python3
"""把分集合成前材料整理为只读送审页。运行时不调用模型或网络。"""
from pathlib import Path
from html import escape as H
import json,csv,hashlib,os,sys,subprocess
from shot_intake import SK, rj, tab, digest,readtab,protect
W=SK.parent
def link(p,t):return f'<a href="{H(str(p))}">{H(t)}</a>'
def rel(p,root):return os.path.relpath(p,root)
def run(root):
 root=root.resolve()
 assert root.parent.name=='制作' and root.name.startswith('v')
 protect(root)
 rec=root/'制片记录'; data=rj(rec/'送审设置.json'); f=rj(rec/'建单配置.json');rows=rj(rec/'镜头预排.json')
 cfg=rj(root.parents[1]/'前期'/f['pre']/'包装文案.json')
 sums=rj(rec/'核价/预算摘要.json');art=rj(rec/'美术板/美术记录.json')
 tmp=rec/'包装质检'
 trialdir=rec/'试读复核';trials={r['shot']:r for r in rj(trialdir/'结果.json')}
 profiles=rj(SK/'assets/角色库/角色总表.json')['entries']
 official={im['path']:(p['role'],im['purpose']) for p in profiles for im in p['images']}
 name=cfg['chapter'];label=data['label'];ep=sums['episode'];n=sums['shots']
 base=sums['plannedCredits'];res=sums['reserveCredits'];cap=sums['proposedCeiling']
 dur=f['totalMs']/1000;body=round(dur-17.9,1)
 assert n==len(rows) and cfg['verse_order']=='row-major'
 money=readtab(root/'费用表.csv')
 assert sum(int(x['首拍预算积分']) for x in money if x['镜号'].startswith('SHOT-'))==base
 assert sum(int(x['补拍预留积分']) for x in money if x['镜号'].startswith('SHOT-'))==res
 assert cap==base+res<=1000
 paths=f['assets']
 assert {str(p.relative_to(root)) for tag in ('场景','道具','角色') for p in (root/tag).glob('*.png')}==set(paths.values())
 artmap={i['path']:i for i in art};items=[]
 for pic in data['actors']:
  k,desc,scene,log=pic
  file=paths[k];info=rj(rec/('图_'+log+'.json'))
  assert digest(Path(info['org']))==digest(root/file) if Path(info['org']).is_file() else True
  items.append(dict(path=file,kind='角色',name=desc,use=scene,prompt=info['req']['prompt'],sha256=digest(root/file),status='待审'))
 for group in ['场景','道具']:
  for path,a in sorted(artmap.items()):
   if not path.startswith(group+'/'):continue
   assert digest(root/path)==a['sha256'],a['name']
   items.append(dict(path=path,kind=group,name=a['name'],use=a['use'],prompt=a['prompt'],sha256=a['sha256'],status='待审'))
 for k,title in [('悟','悟空'),('八','八戒'),('唐','唐僧'),('沙','沙僧'),('音','观音'),('痛','八戒表情')]:
  if k not in paths:continue
  file=paths[k];source=SK/'assets/第73回人物/单人'/Path(file).name
  if k=='痛':source=SK/'assets/第73回人物'/Path(file).name
  if k=='沙':source=next(W.glob('剧集/第四十八回_*/制作/v01/角色/沙僧_单人定型图.png'))
  assert digest(root/file)==digest(source)
  items.append(dict(path=file,kind='复用',name=title,use='仅用于表情，不整板挂图' if k=='痛' else '取角色外形，不带入棚拍底色或原姿势。',prompt='',source=rel(source,W),sha256=digest(source),status='已审'))
 assert set(a['path'] for a in items)==set(paths.values())
 for a in items:
  k=next(k for k,v in paths.items() if v==a['path'])
  a['first']=[s['id'] for s in rows if k in s['first']];a['late']=[s['id'] for s in rows if k in s['late']]
 (rec/'送审素材清单.json').write_text(json.dumps(items,ensure_ascii=False,indent=2)+'\n')
 (root/'送审/素材校验.sha256').write_text(''.join(x['sha256']+'  '+x['path']+'\n' for x in items))
 index=['# '+name+'　形象和素材送审','', '送审版中的造型待确认。首次帧参考与中后段图分开。所有生图仅用内置 Image，即梦按已核参考呈现画内证据，原段须读回。先确认逐秒分镜再送审图音。','']
 for x in items:
  index+=['## '+x['name'],'','[原图](../'+x['path']+')　'+x['status'],'',x['use'],'']
  if x['prompt']:index+=[x['prompt'],'']
  if x.get('source'):index+=['复用自 '+x['source'],'']
 (root/'送审/出图与提示词.md').write_text('\n'.join(index)+'\n')
 scans=rj(rec/'素材文字条码复检.json')
 assert {a['path'] for a in scans}=={x['path'] for x in items}
 assert all((not z['textHits'] or z['path']=='角色/悟空.png') and not z['barcodeCount'] for z in scans)
 totalnew=sum(a['kind']!='复用' for a in items)
 people=[a for a in items if a['kind']=='角色']
 lines=sum(bool(r['actor']) for r in rows)
 layers=sum(len(r['popups']) for r in rows)
 plan=' → '.join(x['id'][-3:] for x in rows)
 checks=[(r['id'],r['actor'],r['voice_id'],r['line']) for r in rows if r['actor']]
 pending=sorted(set(x[1] for x in checks if x[2]=='待选'))
 labelroles='、'.join(pending)
 outcomes=['# '+name+'　口型与声音预检','','这是本地时长测试。未拍摄正戏，尚无可测的口型帧。未选声的角色不临时借声。模型转写只用于排查读音，原字幕始终从对白表读取。','','| 原镜号 | 角色及声线 | 镜长 | 原始文件 | 试读有声跨度 | 镜内余量 | 核对项 |','|---|---|---:|---:|---:|---:|---|']
 for r in rows:
  if not r['actor']:continue
  num=r['id'];t=trials.get(num)
  if not t:outcomes.append(f"| {num} | {r['actor']} · 待选 | {r['d']} | — | — | — | 未试读 |");continue
  assert t['text']==r['line'] and t['voice_id']==r['voice_id'] and digest(root/t['wav'])==t['sha256']
  outcomes.append(f"| {num} | {r['actor']} · {r['voice_id']} | {r['d']} | {t['raw']:.2f} | {t['active']:.2f} | {t['available']-t['active']:.2f} | {t['note']} |")
 outcomes+=['','各时长单位为秒。余量按镜长减去有声跨度计算，不代表前后都可用。每句从含片头的绝对时码标注，实录后检查停顿、音素、起止和听者。','',data['hearing'],'','[明细](试读复核/结果.json)　[口型与语音验收表](../口型与语音验收表.csv)']
 if (trialdir/'二次校音/复听结论.json').is_file():outcomes+=['','[二次校音记录](试读复核/二次校音/复听结论.json) **计时用**，不作为成片配音。']
 (rec/'计时核查.md').write_text('\n'.join(outcomes)+'\n')
 md=[f'# 《真假西游记》{name} · {label}', '', '　'.join(cfg['couplet']),'',f'**第一阶段待审**　{n} 镜 · 正戏 {body} 秒 · 总长 {dur} 秒 · 720 × 1280 · 30 fps · {round(dur*30)} 帧。尚未发起付费动画。', '',
 '[打开送审页](第一阶段送审.html)　[前期剧本](../../前期/'+f['pre']+'/剧本.md)　[逐镜分镜](../../前期/'+f['pre']+'/分镜.md)　[包装原文](../../前期/'+f['pre']+'/包装文案.json)　[源文件校验](前期源稿.sha256)',
 '','## 播放与连戏','',f"按 {ep} 正式分镜中的成片时码建表，包含开场 4.9 秒。剧本中的估时只作校对。镜号保留，含片头的入帧从 0 起，出帧不含在本镜。",'',plan,'',data['story'],'',data['continuity'],'',data['risk'],'','[逐镜表](镜头表.csv)　[首帧隔离](首帧隔离表.csv)　[首帧参考清单](制片记录/首帧独立配方.json)','',
 '## 角色和画面','',f'本轮共 {totalnew} 张新图，包含 {len(people)} 张人物表演与定型参考。{len(items)-totalnew} 张已审图按原文件哈希复用，含八戒表情、无粉底沙僧。所有新造型和费用均待核准。','',data['design'],'','[样张与最终提示词](送审/出图与提示词.md)　[用图明细](制片记录/送审素材清单.json)　[校验清单](送审/素材校验.sha256)　[人物档案](../../../../真假西游记_人物档案.html)','',
 f"对 {len(items)} 张生产参考图逐一筛查。新图无文字与条码命中。已审悟空图的金箍棒有一次低置信文字命中，放大确认为原有金纹。[局部](制片记录/悟空疑似字复核.jpg) 与[筛检原始结果](制片记录/素材文字条码复检.json)均保留。后续生成原片仍须逐镜检查，不能沿用静帧检查结论。",'',
 '## 对白和屏幕','',f'按原稿登记 {lines} 句台词，含 1 句画外音。画内证据 {layers} 条。底部对白始终单行，分句顺次换，按实际发音落时码。预排正文逐字匹配剧本。已选角色完成 {len(trials)} 句计时试读。{labelroles}尚待选择常驻声音。','',data['hearing'],'','[对白与画内证据](对白与浮窗表.csv)　[试读核查](制片记录/计时核查.md)　[声画验收表](口型与语音验收表.csv)　[检查规则](../../../../xiyou-postproduction/07_人物建档与声画同步.md)','',
 '## 包装','', '[片头](包装/intro.mp4) 147 帧，4.9 秒。 [片尾](包装/outro.mp4) 390 帧，13 秒。复用木子片头音乐，真经 150 帧，提醒页 240 帧，提醒文字动态出现，保留原音乐，无人声朗读。','',
 '按行读真经，左上至右上再到下一行。','', '| 左 | 右 |','|---|---|','| '+cfg['verse'][0]+' | '+cfg['verse'][1]+' |','| '+cfg['verse'][2]+' | '+cfg['verse'][3]+' |','','平安交大提醒您：  ',*[s+'  ' for s in cfg['warning']],'','本视频含AI生成内容｜制作：'+cfg['credit'],'','[帧数、画幅和字距验收](制片记录/包装质检/验收.md)　[翻页抽检](制片记录/包装质检/翻页抽检.jpg)']
 md+=['','## 核价与开拍条件','',f'按 A 版 Seedance 2.0 Fast VIP、9∶16、720p、每镜单条估算。现有同规格多参考节点 4–7 秒为每秒 6 即梦积分。正戏逐镜向上取整，最低 4 秒，计 {sums["plannedSeconds"]} 秒，首拍 {base} 分。建议预留 {sums["reserveSeconds"]} 秒即 {res} 分，共申请 {cap} 分。预留只用于本集，未留用的 {1000-cap} 分不自动授权。当前动画支出和在途均为 0。','', '已使用内置 Image 生成静图，单图价格未返回。包装、试读和校验均在本地处理。画内文字由即梦直接拍清。未调用其他付费渠道。生成任何视频前先请用户确认本批重要帧、人物形象和可听样音，复用项也包括在内。按真实图音参考、模型和时长另核费用。未获批的造型、声线和付费节点分别保留状态。','', '[逐镜预算](费用表.csv)　[图像、动画、微调单价与可用性](制片记录/核价/核价说明.md)　[同规格询价](制片记录/核价/同规格只读询价.json)','', '## 前期取材依据','',data['sources']]
 (root/'工作单.md').write_text('\n'.join(md)+'\n')
 presentation={k:v for k,v in data.items() if k!='actors'}
 presentation.update(name=name,label=label,ep=ep,chapter=cfg,lines=lines,popups=layers,n=n,body=body,duration=dur,base=base,res=res,cap=cap,items=[{k:v for k,v in z.items() if k not in ('prompt','sha256','source')} for z in items],pending=labelroles,shots=[dict(id=z['id'],title=z['title'],time=z['src']['时长'],actor=z['actor'],off=z['off'],line=z['line'],voice=z['voice_id'],mark=z['guard'],f=z['first'],after=z['late'],ui=z['popups'],cam=z['src']['景别/机位'],action=z['src']['动作'],sfx=z['fx'],cost=next(t['首拍预算积分'] for t in money if t['镜号']==z['id'])) for z in rows],assets=paths)
 series=(SK/'模板/第一阶段送审页.html')
 if series.is_file():(root/'第一阶段送审.html').write_text(series.read_text().replace('/*REVIEW_DATA*/{}',json.dumps(presentation,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')))
 print(name,n,lines,layers,totalnew,len(items),cap)
if __name__=='__main__':
 for q in sys.argv[1:]:run(Path(q))
