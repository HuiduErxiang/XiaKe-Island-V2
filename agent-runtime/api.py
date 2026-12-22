import conversations, dialogue, workflow
import cang, bridge
import threading, re
parsers = threading.BoundedSemaphore(2)

def rank(rows, brief):
 def terms(text):
  return {m.group(1) or m.group(0) for m in re.finditer(r'[a-z0-9]+|(?=([一-鿿]{2}))',text.lower())}
 query=terms(brief)
 hits=[]
 for row in rows:
  common=query & terms(row['text'])
  if common:
   hits.append(dict(row,matched=sorted(common)[:8],score=len(common)))
 return sorted(hits,key=lambda r:-r['score'])[:5]

import json,subprocess,sys,sqlite3,os
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
ROOT=Path(os.environ.get('JARVIS_STATE','/var/lib/jarvis-agents'))
class API(BaseHTTPRequestHandler):
 def reply(self,status,data):
  body=json.dumps(data,ensure_ascii=False).encode(); self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
 def do_GET(self):
  from urllib.parse import urlparse,parse_qs
  path=urlparse(self.path); q=parse_qs(path.query)
  if path.path in ('/','/workflow'):
   body=Path(__file__).with_name('index.html' if path.path=='/' else 'workflow.html').read_bytes(); self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body);return
  if path.path=='/health': return self.reply(200,{'status':'ok'})
  with cang.connect() as c:
   c.row_factory=sqlite3.Row
   if path.path=='/conversations':
    c.execute('BEGIN')
    t=q.get('thread',[None])[0]
    rows=conversations.history(c,t)
    if t:return self.reply(200,dict(items=rows,workflow=workflow.view(c,t)))
    states={r[0]:r[1] for r in c.execute("SELECT thread,CASE WHEN json_extract(state,'$.paused') THEN 'paused' WHEN json_extract(state,'$.proposal') IS NOT NULL THEN 'decision' ELSE json_extract(state,'$.status') END FROM workflows")}
    for r in rows:r['workflow']=states.get(r['thread'])
    return self.reply(200,dict(items=rows))
   if path.path=='/word':
    w=workflow.load(c,q.get('thread',[''])[0])
    i=q.get('id',[''])[0]
    if not w or i not in w['history']:return self.reply(404,{})
    row=workflow.job(c,i)
    if row['status']!='review' or json.loads(row['payload'])['stage'] not in ('delivery','opinion'):return self.reply(404,{})
    body=workflow.document(row['result'])
    self.send_response(200)
    self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.wordprocessingml.document')
    self.send_header('Content-Disposition','attachment; filename="jarvis-'+i[:8]+'.docx"')
    self.send_header('Content-Length',str(len(body)))
    self.end_headers()
    return self.wfile.write(body)
   if path.path=='/jobs': rows=c.execute('SELECT id,role,status,result,error,created FROM jobs ORDER BY created DESC LIMIT 100').fetchall()
   elif path.path.startswith('/jobs/'):
    rows=c.execute('SELECT * FROM jobs WHERE id=?',(path.path.split('/')[-1],)).fetchall()
    if not rows:return self.reply(404,{'error':'not_found'})
   elif path.path=='/assets':
    term=q.get('q',[''])[0]
    rows=c.execute('SELECT a.*,p.source_ref,p.parent_ids,p.reviewer,p.kind FROM public_assets a LEFT JOIN asset_provenance p ON p.asset_id=a.id WHERE instr(a.text,?)>0 OR instr(a.analysis,?)>0 ORDER BY a.created DESC LIMIT 100',(term,term)).fetchall()
   else:return self.reply(404,{'error':'not_found'})
  self.reply(200,{'items':[dict(r) for r in rows]})
 def do_POST(self):
  try:
   n=int(self.headers.get('Content-Length','0'))
   if self.path.startswith('/preview?'):
    from urllib.parse import urlparse,parse_qs
    ext=parse_qs(urlparse(self.path).query).get('ext',[''])[0]
    if ext not in ('txt','md','csv','docx','xlsx','pptx','pdf'):return self.reply(400,{'error':'不支持此文件类型'})
    if not 0<n<=8388608:return self.reply(413,{'error':'文件超过 8 MB'})
    if not parsers.acquire(False):return self.reply(429,{'error':'解析繁忙，请稍后重试'})
    try:
     self.connection.settimeout(20)
     result=subprocess.run([sys.executable,str(Path(__file__).with_name('extract.py')),ext],input=self.rfile.read(n),capture_output=True,timeout=12,env={k:v for k,v in os.environ.items() if k!="DEEPSEEK_API_KEY"})
     if result.returncode:return self.reply(422,{'error':'无法提取正文。请检查格式、加密或扫描件，过长文档请拆分。'})
     return self.reply(200,json.loads(result.stdout))
    finally:parsers.release()
   if not 0<n<=262144: return self.reply(413,{'error':'body_size'})
   d=json.loads(self.rfile.read(n)); path=self.path.split('?')[0]
   if not isinstance(d,dict):raise ValueError()
   if path=='/chat':
    with cang.connect() as c:turn=conversations.send(c,d)
    return self.reply(201,turn)
   if path=='/medical':
    if not isinstance(d.get('text'),str) or not d['text'].strip():raise ValueError()
    with cang.connect() as c:return self.reply(200,cang.medical.retrieve(c,d['text']))
   if path=='/recommend':
    brief=d.get('text')
    if not isinstance(brief,str) or not brief.strip():raise ValueError()
    with cang.connect() as c:
     c.row_factory=sqlite3.Row
     return self.reply(200,{'items':rank(c.execute('SELECT id,title,text FROM public_assets ORDER BY created DESC'),brief[:2000])})

   def value(k,required=False):
    v=d.get(k,'')
    if not isinstance(v,str) or '\0' in v or len(v.encode())>110000 or (required and not v.strip()):raise ValueError(k)
    return v
   if path=='/jobs':
    role=value('role',True)
    if role not in ('material','content'):raise ValueError('role')
    ids=d.get('source_ids',[])
    if not isinstance(ids,list) or any(not isinstance(x,str) or not x for x in ids): raise ValueError('source_ids')
    auto=d.get('medical') is True
    if role=='content' and not ids and not auto:raise ValueError('content requires source_ids')
    if len(ids)>12 or any(len(i)!=36 for i in ids):raise ValueError()
    ident=cang.submit(role,value('text',True),ids,value('source_ref') or '未提供外部来源',auto)
   elif re.fullmatch(r'/jobs/[a-f0-9-]{36}/(approve|finalize)',path):
    _,_,job,action=path.split('/')
    reviewer=value('reviewer',True)
    if action=='approve':
     ident=cang.approve(job,'material',reviewer)
    else:
     ident=cang.approve(job,'content',reviewer,value('text',True),value('source_ref') or '人工定稿')
    if not ident:return self.reply(409,{'error':'invalid_transition_or_input'})
   else:return self.reply(404,{'error':'not_found'})
   self.reply(201,{'id':ident})
  except workflow.Conflict as ex:self.reply(409,{'error':str(ex)})
  except dialogue.Unavailable:self.reply(503,{'error':'对话服务暂时繁忙，请重试或手动选择工作模式。'})
  except (ValueError,TypeError) as e:self.reply(400,{'error':'缺少可引用证据，请更换主题或手选素材' if str(e)=='no_evidence' else 'invalid_input'})
  except subprocess.TimeoutExpired:self.reply(503,{'error':'operation_timeout_check_state_before_retry'})
# Keep WAL sidecars owned by the service while private maintenance reads the DB.
keeper=cang.connect()
workflow.init(keeper)
keeper.execute('SELECT count(*) FROM public_assets').fetchone()
bridge.start()
threading.Thread(target=ThreadingHTTPServer(('172.19.0.1',8765),API).serve_forever,daemon=True).start()
ThreadingHTTPServer(('127.0.0.1',8765),API).serve_forever()
