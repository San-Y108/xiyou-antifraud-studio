"""本地角色资料。直接输入姓名查图、声线、配音实录。--check 验证副本。"""
import argparse, collections, csv, json, os, shutil, sys, tempfile
from pathlib import Path
from cast_registry import D, L, W, js, sha, save
from cast_archive import DEFAULT, PREVIEW, records

INDEX = D / '复用清单.json'
# 每位主角优先展示能体现情绪区别的演出，不改变实际镜号或其余台词的顺序。
FAVORITE = {
    'WK':'EP005-012', 'BJ':'EP008-001', 'TS':'EP005-010','SS':'EP005-014',
    'HH':'EP012-022','JP':'EP005-001','BY':'EP011-007_02','GP':'EP009-006',
    'LG':'EP009-019','TG':'EP008-021','GC':'EP008-011_02',
}

def rel(p):
    return str(p.relative_to(W))

def link(text, file, here=D):
    return '[' + text.replace('|','｜') + '](' + os.path.relpath(file, here).replace(' ','%20') + ')'

def must(test, message):
    if not test:
        raise ValueError(message)

def store(source, expected, target):
    """副本独立于各集目录。不同内容不覆盖原件或上次存档。"""
    must(source.is_file() and sha(source)==expected,'来源缺失或内容已变 '+str(source))
    if target.exists() and sha(target)!=expected:
        target=target.with_name(target.stem+'_'+expected[:12]+target.suffix)
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
            tmp=Path(f.name)
        try:
            shutil.copyfile(source,tmp)
            must(sha(tmp)==expected,'复制时发现变更 '+str(source))
            tmp.replace(target)
        finally:
            if tmp.exists():tmp.unlink()
    must(sha(target)==expected,'已有副本内容与确认版不同 '+str(target))
    return dict(path=rel(target),source=rel(source),sha256=expected)

def approved_clips():
    """从确认过的制作版逐句取样，不用临时原音、预排或混合音轨。"""
    out=collections.defaultdict(list)
    for ep,record in js(D/'成片基准.json')['episodes'].items():
        ind=W/record['index']; post=ind.parents[1]
        must(sha(ind)==record['index_sha256'],ep+' 采用版已变，请取消旧映射或按用户确认的版本重新登记')
        proof=js(post/'复查/终片复验.json')
        must(proof['校验']==record['sha256'] and proof['文件']==record['video'] and proof['技术通过'] and proof['口型实测表就绪'],ep+' 成片与基准不符')
        with (post/'配音记录/成片复核/逐句音轨验收.csv').open(encoding='utf-8-sig') as f:
            checks={t['镜次']:t for t in csv.DictReader(f)}
        adopted=js(ind)
        must(len(checks)==record['lines']==len(adopted) and checks.keys()==adopted.keys(),ep+' 录音数量不符')
        for key,t in adopted.items():
            q=checks[key]
            must(q['复查']=='已核' and q['选声ID']==t['voice_id'] and q['采用哈希']==t['sha256']
                and q['角色']==t['role'] and q['原句']==t['original_text'],key+' 未能确认本条录音')
            out[t['role']].append(dict(key=key,ep=ep,shot=t['shot'],voice_id=t['voice_id'],
                text=t['original_text'],wav=post/t['wav'],digest=t['sha256'],
                meta=rel(post/t['json']),start_ms=q['声起毫秒含'],end_ms=q['声止毫秒不含']))
    return out

def sync(catalog):
    voices=js(L/'已确认.json')['roles']
    clips=approved_clips()
    entries=catalog['entries']; legends={e['ep']:e['title'] for e in catalog['episodes']}
    must(not set(clips)-{a['role']for a in entries},'已发行过的角色缺少档案')
    rows=[];data={};aliases={}
    for a in entries:
        name=a['role'];code=a['id']; folder=W/a['roleDir']; ref=voices.get(name)
        for alias in [name,code,*a['alias']]:
            must(aliases.setdefault(alias,name)==name,'别名冲突 '+alias)
        must(a.get('voice_id')==(ref or {}).get('id'),name+' 定声已变')
        z=data[name]=dict(id=code,alias=a['alias'],detail=rel(folder/'复用.md'),look=a['look'],acting=a['direct'],
            images=[],voice_id=a.get('voice_id'),voice_label=a.get('description',a['voicestatus']),
            settings=rel(L/'已确认.json') if ref else None,samples=[],takes=[])
        images=[];audio=[];takes=[];imlinks=[]
        for q in a['images']:
            p=W/q['path'];purpose=q['purpose']
            usage='识别' if '识别' in purpose else '表情' if '表情' in purpose else '合板' if ('合板' in purpose or '双人图' in purpose) else '单人'
            desc=store(p,q['sha256'],folder/('造型' if usage=='单人' else '仅作参考')/p.name)
            z['images'].append(dict(desc,use=usage,note=purpose))
            images.append('- '+link(usage+' · '+purpose,W/desc['path'],folder))
            if usage in ('单人','合板'):
                title='合板' if usage=='合板' else ('虎形' if code=='HX' else p.stem.split('_')[1] if code in ('HH','JP') else '单人图')
                imlinks.append(link(title,W/desc['path']))
        label=a['voicestatus']
        if ref:
            must(ref.get('confirmed') is True,name+' 未确认')
            label=ref['code']+' '+ref['description']
            audio.extend(['固定编号 **'+ref['id']+'**　'+label+'。模型 '+ref['model']+'，音高调整 '+format(ref['pitch'],'+g')+' 半音。',
                '',link('正式配置',L/'已确认.json',folder)+' 按角色「'+name+'」读取。使用原始参数和定音参考合成新台词。成片干声只用作听感与演绎对照。',''])
            if ref.get('reference'):
                v=ref['reference'];t=store(L/v['path'],v['sha256'],folder/'定声'/('定音_'+Path(v['path']).name))
                z['reference']=dict(t,text=v['text'])
                audio.extend(['- '+link('合成用定音参考',W/t['path'],folder)+'　'+v['text']])
            else:
                z['mix']=ref['mix']
                audio.append('- 固定混声配方 '+ref['mix']+'，种子 '+str(ref['settings']['seed'])+'。按配方合成，试听录音只作比对。')
            for j,v in enumerate(ref['samples'],1):
                t=store(L/v['path'],v['sha256'],folder/'定声'/('确认试听%02d_'%j+Path(v['path']).name))
                z['samples'].append(dict(t,text=v['text'],emotion=v.get('emotion')))
                audio.append('- '+link('试听 · '+(v.get('emotion')or str(j)),W/t['path'],folder)+'　'+v['text'])
        else:
            audio.append('本集无独立台词，动作声单独处理。后续若新增对白，先选声。' if a.get('sfx') else '尚待用户选声，不能借用别人的定音。')
        for i in clips[name]:
            meta=js(W/i['meta'])
            must(meta['sha256']==i['digest'] and meta['voice_id']==i['voice_id'],i['key']+' 干声参数不符')
            u=store(i['wav'],i['digest'],folder/'成片干声'/(i['key']+'.wav'))
            t={k:v for k,v in i.items() if k not in ('wav','digest')}
            t.update(u);t['current']=i['voice_id']==z['voice_id'];z['takes'].append(t)
            what=legends[i['ep']]+' '+i['key'].split('-')[-1]
            active='' if t['current'] else ' 【旧声线，仅存档】'
            takes.append('- '+link(what,W/t['path'],folder)+active+'　'+i['text']+'　'+link('录制参数',W/t['meta'],folder))
        current=[t for t in z['takes'] if t['current']]
        example=next((t for t in current if t['key'].endswith(FAVORITE.get(code,'not-found'))),current[0] if current else None)
        z['example']=example['path'] if example else None
        title=link(name,folder/'复用.md')
        if not imlinks and z['images']:
            imlinks.append(link('识别图', W/z['images'][0]['path']))
        demo=link(label,W/z['example']) if example else (link(label+' · 试音',W/z['samples'][0]['path']) if z['samples'] else label)
        rows.append('| '+title+' | '+'、'.join(imlinks)+' | '+demo+' | '+str(len(z['takes']))+' |')
        card=['# '+name+'　'+code,'',link('返回全角色清单',D/'复用清单.md',folder)+'　·　'+link('原始档案',folder/'档案.md',folder),'',
            '可查名称　'+'、'.join([name]+a['alias']),'',a['look'],'',a['direct'],'','## 造型选择','',*images,'',
            '多人图、合板、表情表和识别剧照仅用于比对。单人镜头用指定形态，禁止整板送入首帧。','','## 配音','',*audio]
        if takes:card.extend(['','## 成片采用的干声','',*takes])
        save(folder/'复用.md','\n'.join(card)+'\n')
    extra=js(D/'补充造型.json')
    for actor in extra:
        must(sha(W/actor['path'])==actor['sha256'],'补充造型来源有变')
        for alias in [actor['role']]+actor['alias']:
            must(aliases.setdefault(alias,actor['role'])==actor['role'],'别名冲突 '+alias)
        data[actor['role']]=actor
    summary=dict(root='所有 path 相对于项目根目录。以已确认.json 控制定声，成片干声仅供对照。',voiceRevision=sha(L/'已确认.json'),
                 castRevision=sha(D/'登记.json'),baselineRevision=sha(D/'成片基准.json'),alias=aliases,roles=data,legacy=rel(D/'往集参考/往集角色.json'))
    save(INDEX,json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
    n=sum(len(x) for x in clips.values())
    doc=['# 《真假西游记》人物造型与配音','','**点人物看全部造型，点声线听实际成片采用的干声。** 形象分状态使用，配音按同一角色的正式编号跨集复用。','',
         f'现有 {len(entries)} 份角色档案、{len(voices)} 条已确认声线。五集成片基准共收录 {n} 句采用干声。下表字母只在对应角色和该轮选声中有效。','',
         '| 人物档案 | 已用造型 | 声线与实录 | 干声句数 |','|---|---|---|---:|',*rows,'','## 其他形象','']
    for a in extra:doc.append('- '+link(a['role'],W/a['path'])+'　'+a['direct'])
    doc+=['- [第二十七回及第七十三回](往集参考/说明.md)　白骨精、蜘蛛精的不同面貌、过往声音和群聊头像。旧片混音不作为选声依据。','',
          '## 下次开工','',
          '1. 先按人物身份查当前形态。合板只取对应人物，双人镜不能把听者的嘴分配给画外声。','2. [定声原件](../声线库/已确认.json)是合成参数的唯一依据。悟空使用固定混声配方，其余有声角色使用各自的参考录音。选声剧照、历史录音与已通过的定音分开存放。',
          '3. 新集直接用原角色名和新台词生成干声。切换情绪可以重演，保持角色编号不变。生成视频前先按[开拍前确认](../../04_每集技能与生产流程.md#开拍前确认)送交本批重要帧、人物形象和声音。复用也展示，用户确认三项后再生成。','',
          '[系列工作流](../../../系列工作流.md)　·　[制片版索引](复用清单.json)　·　[五集成片基准](成片基准.json)　·　[五集逐句原稿](五集对白选声索引.csv)']
    save(D/'复用清单.md','\n'.join(doc)+'\n')

def lookup(name):
    data=js(INDEX)
    must(data['voiceRevision']==sha(L/'已确认.json') and data['castRevision']==sha(D/'登记.json')
         and data['baselineRevision']==sha(D/'成片基准.json'),'索引与来源版本不同，请运行 python3 scripts/cast_registry.py --no-html')
    role=data['alias'].get(name.strip())
    if not role:
        # 未选定角色只返回留档线索，绝不能给其补造一个正式声线编号。
        if name.strip() and any(records(DEFAULT, name.strip())):
            return name.strip(),dict(voice_id=None, direct='本机留档，未定为系列基准。先核实本回身份、造型和声线。')
        old=W/data['legacy']
        if old.is_file():
            ref=js(old)
            for a in ref['roles']+ref['avatars']:
                if name.strip() in [a['role']]+[t['name'] for t in a.get('variants',[])]:
                    return a['role'],dict(detail=rel(old.with_name('说明.md')),voice_id=None,
                        direct='往集参考。旧片混音、群聊头像不作为新集定声和单人定型。')
        raise ValueError('未在已登记身份中查到「'+name+'」。新角色先审图、选声。')
    return role,data['roles'][role]

def verify():
    data=js(INDEX);seen={};counts=collections.Counter()
    def verify_file(path,digest):
        p=W/path
        if path not in seen:seen[path]=sha(p)
        must(seen[path]==digest,path+' 与原件不符')
    for name,item in data['roles'].items():
        role,a=lookup(name)
        must(role==name,name+' 角色指向错误')
        if 'path' in a:
            verify_file(a['path'],a['sha256']);continue
        for key in ('images','samples','reference','takes'):
            items=a.get(key,[])
            for q in ([items] if isinstance(items,dict) else items):
                verify_file(q['path'],q['sha256']);verify_file(q['source'],q['sha256']);counts[key]+=1
        if a.get('voice_id'):
            v=js(L/'已确认.json')['roles'][name]
            must(v['id']==a['voice_id'] and v['confirmed'] is True,name+' 编号未确认')
            counts['voices']+=1
    if DEFAULT.is_dir():
        counts['archive']=sum(1 for _ in records(DEFAULT,verify=True))
    print(dict(counts),'来源与归档一致')

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('name',nargs='?');ap.add_argument('--check',action='store_true')
    opt=ap.parse_args()
    try:
        if opt.check:verify()
        elif opt.name:
            name,a=lookup(opt.name)
            print(name,a.get('voice_id') or '无独立定声',a.get('voice_label',''))
            print(a.get('direct',a.get('acting','')))
            for q in a.get('images',[]):print(q['use'],q['note'],q['path'])
            for sample in a.get('samples', []):
                print('本人试听',sample['path'],sample.get('text',''))
            for k in ('detail','example','settings','path'):
                if a.get(k):print(k,a[k])
            for item in records(DEFAULT, name):
                print('留档', item['形态'],item['来源'],item['类别'],'仅作对照')
                for field in ('图','音'):
                    if field in item:
                        print(field, item[field].get('编号',''), rel(DEFAULT/item[field]['文件']))
        else:print(DEFAULT/PREVIEW if (DEFAULT/PREVIEW).is_file() else INDEX.with_name('复用清单.md'))
    except (KeyError,ValueError,OSError) as err:
        sys.exit(str(err))
