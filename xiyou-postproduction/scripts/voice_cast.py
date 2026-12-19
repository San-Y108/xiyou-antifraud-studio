#!/usr/bin/env python3
"""系列选声的本地入口。预览不写档，确认时只接收已有候选编号。"""
from pathlib import Path
from datetime import datetime
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import argparse,hashlib,os,json,secrets,time,webbrowser,sys,tempfile,fcntl
base=Path(__file__).resolve().parents[1]
D=base/'assets/声线库'
def hashfile(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
def library():
 obj=read(D/'当期候选.json');return obj['roles'],hashfile(D/'当期候选.json')
def current():
 p=D/'已确认.json'
 return read(p) if p.exists() else dict(roles={})
def revision():
 p=D/'已确认.json'
 return hashfile(p) if p.exists() else ''
def summary():
 lib,d=library()
 return dict(digest=d,rev=revision(),choices={r:t['code'] for r,t in current()['roles'].items() if r in lib and t.get('id')==lib[r].get(t.get('code'),{}).get('id') and t.get('confirmed') is True})
def apply(payload, *, html=True):
 if not isinstance(payload,dict):raise ValueError('选择单格式不完整。')
 lib,d=library()
 if payload.get('digest')!=d:raise ValueError('候选版本变化，请重新打开选声页。')
 choices=payload['choices']
 if not isinstance(choices,dict) or not choices or any(r not in lib or not isinstance(c,str) or c not in lib[r] for r,c in choices.items()):raise ValueError('角色或声线编号无效。')
 with (D/'.record.lock').open('a') as lock:
  fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
  if d!=library()[1]:raise ValueError('候选已变更，请重新核对。')
  if 'rev' in payload and payload['rev']!=revision():raise ValueError('选角已更新，请刷新后查看最新确认记录。')
  conf=current()
  now=datetime.now().astimezone().isoformat(timespec='microseconds')
  for r,c in choices.items():
   v=lib[r][c]
   for a in ([v['reference']] if v.get('reference') else [])+v['samples']:
    if hashfile(D/a['path'])!=a['sha256']:raise ValueError('参考音频校验失败 '+r)
   previous=conf['roles'].get(r,{})
   if previous.get('confirmed') is True and all(previous.get(k)==e for k,e in v.items()):continue
   conf['roles'][r]=dict(v,confirmed=True,confirmedAt=now,catalogSha256=d)
  if conf==current():return summary()
  conf['updated']=now
  q=D/'已确认.json'
  if q.exists():
   (D/'历史').mkdir(exist_ok=True)
   (D/'历史'/(str(time.time_ns())+'.json')).write_bytes(q.read_bytes())
  with tempfile.NamedTemporaryFile('w',dir=D,delete=False,encoding='utf-8') as f:
   json.dump(conf,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
  os.replace(f.name,q)
  if (D.parent/'角色库/登记.json').is_file() and (base/'scripts/cast_registry.py').is_file():
   import contextlib,importlib
   warnings=[]
   for mod in (('cast_registry','audition_page','five_ready') if html else ('cast_registry',)):
    if not (base/'scripts'/(mod+'.py')).is_file():continue
    try:
     with contextlib.redirect_stdout(sys.stderr):
      refresh=importlib.import_module(mod).build
      if html:refresh()
      else:refresh(html=False)
    except Exception as ex:
     warnings.append(mod)
     print('声线已保存，需重建',mod,str(ex),file=sys.stderr)
   if warnings:return dict(summary(),warning='声线已保存，以下索引未刷新，请重建 '+', '.join(warnings))
 return summary()
def serve(open_page=True,four=False):
 key='/'+secrets.token_urlsafe(22)+'/'
 root=base.parent/'真假西游记_角色选声.html'
 class H(BaseHTTPRequestHandler):
  def log_message(self,*a):pass
  def emit(self,obj,code=200):
   binary=isinstance(obj,bytes)
   if not binary:obj=json.dumps(obj,ensure_ascii=False).encode()
   self.send_response(code);self.send_header('Content-Type',('text/html' if binary else 'application/json')+'; charset=utf-8')
   self.send_header('Cache-Control','no-store');self.send_header('X-Frame-Options','DENY');self.send_header('Referrer-Policy','no-referrer')
   self.send_header('Content-Length',str(len(obj)));self.end_headers();self.wfile.write(obj)
  def do_GET(self):
   if self.headers.get('Host')!=host:self.emit({},403);return
   if self.path in (key,key+'all'):self.emit(root.read_bytes())
   elif self.path==key+'four':self.emit((base.parent/'真假西游记_四人试声.html').read_bytes())
   elif self.path==key+'state': self.emit(summary())
   else:self.emit({},404)
  def do_POST(self):
   if self.headers.get('Host')!=host or self.headers.get('Origin')!='http://'+host or self.path!=key+'save' or self.headers.get('Content-Type')!='application/json':
    self.emit({},403);return
   try:
    n=int(self.headers.get('Content-Length',0))
    if not 0<n<8192:raise ValueError('内容过长。')
    obj=json.loads(self.rfile.read(n))
    if not isinstance(obj,dict) or 'rev' not in obj:raise ValueError('缺少确认版本。')
    self.emit(apply(obj))
   except (OSError,TypeError,ValueError,KeyError) as e:self.emit({'error':str(e)},400)
 srv=ThreadingHTTPServer(('127.0.0.1',0),H)
 host='127.0.0.1:'+str(srv.server_port)
 address='http://'+host+key+('four' if four else '')
 print(address,flush=True)
 if open_page:webbrowser.open(address)
 srv.timeout=14400
 try:
  while True:
   before=time.monotonic();srv.handle_request()
   if time.monotonic()-before>14399:break
 except KeyboardInterrupt:pass
 finally:srv.server_close()
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__)
 group=p.add_mutually_exclusive_group()
 group.add_argument('--serve',action='store_true')
 group.add_argument('--apply',type=Path,help='导入用户确认的选声 JSON')
 group.add_argument('--choose',nargs='+',help='按用户明确指定的 角色=编号 写入')
 p.add_argument('--no-browser',action='store_true')
 p.add_argument('--no-html',action='store_true',help='对话选声或导入时只更新人物与声线，不重做网页和五集预排')
 p.add_argument('--four',action='store_true',help='直接打开试声 04 的四人页面')
 a=p.parse_args()
 if a.serve:serve(not a.no_browser,a.four)
 else:
  if a.apply:data=apply(read(a.apply),html=not a.no_html)
  elif a.choose:
   pairs=[i.split('=',1) for i in a.choose];d=dict(pairs)
   if len(d)!=len(pairs):p.error('每个角色只选一个声线')
   data=apply(dict(digest=library()[1],choices=d),html=not a.no_html)
  else:data=summary()
  print(json.dumps(data,ensure_ascii=False,indent=2))
