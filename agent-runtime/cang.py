import medical,workflow
"""藏经阁v2. Only the API account opens the database online."""
import json, sqlite3, time, uuid
from pathlib import Path

DB = Path('/var/lib/cang-v2/藏经阁v2.sqlite')
SOCKET = '/run/cang-v2/jobs.sock'

def connect():
    c = sqlite3.connect(DB.as_uri()+'?mode=rw', uri=True, timeout=20)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c

def submit(role, text, ids, ref,auto=False):
    ident = str(uuid.uuid4())
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        if any(not c.execute('SELECT 1 FROM public_assets WHERE id=?',(i,)).fetchone() for i in ids):
            raise ValueError('unknown source')
        data=dict(text=text,source_ids=ids,external_source=ref)
        if auto:
            if role!='content' or ids:raise ValueError()
            data['medical']=medical.retrieve(c,text)
            if not data['medical']['evidence']:raise ValueError('no_evidence')
            data['source_ids']=list(dict.fromkeys(e['asset'] for e in data['medical']['evidence']))
        payload=json.dumps(data,ensure_ascii=False)
        c.execute("INSERT INTO jobs VALUES(?,?,?,'pending',NULL,NULL,?)",(ident,role,payload,time.time()))
    return ident

def approve(job_id, role, reviewer, final=None, ref=None):
    ident = str(uuid.uuid4())
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        job=c.execute("SELECT * FROM jobs WHERE id=? AND role=? AND status='awaiting_review'",(job_id,role)).fetchone()
        if not job: return None
        payload=json.loads(job['payload'])
        text=final if role=='content' else payload['text']
        analysis='人工定稿；非新增事实来源' if final else job['result']
        c.execute("INSERT INTO assets(id,job_id,title,text,analysis,created,scope) VALUES(?,?,?,?,?,?,'public')",
                  (ident,job_id,text[:100],text,analysis,time.time()))
        c.execute('INSERT INTO asset_provenance VALUES(?,?,?,?,?)',
                  (ident,ref or payload.get('external_source'),json.dumps(payload.get('source_ids',[])),reviewer,'final' if final else 'source'))
        c.execute("UPDATE jobs SET status='approved' WHERE id=?",(job_id,))
    return ident

def queue(req):
    role=req['role']
    if role not in ('material','content'):raise ValueError()
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        if req['action']=='recover':
            workflow.recover(c,role)
            c.execute("UPDATE jobs SET status='interrupted',error='Worker restarted' WHERE role=? AND status='running'",(role,))
        elif req['action']=='claim':
            job=c.execute("SELECT id,payload FROM jobs WHERE role=? AND status='pending' AND NOT EXISTS (SELECT 1 FROM workflows w WHERE w.thread=json_extract(jobs.payload,'$.workflow') AND json_extract(w.state,'$.paused')=1) ORDER BY created LIMIT 1",(role,)).fetchone()
            if not job:return None
            data=json.loads(job['payload'])
            if 'workflow' in data:
                if not workflow.valid(c,data):
                    workflow.complete(c,job['id'],None,'证据状态已改变，请从第一步重新检索。')
                    return None
            elif 'medical' in data:
                if data['medical']!=medical.retrieve(c,data.get('query',data['text'])):
                    c.execute("UPDATE jobs SET status='failed',error='证据状态变化，请重新检索' WHERE id=?",(job['id'],))
                    return None
            elif role=='content' and not data.get('attached_text'):
                sources=[]
                for key in data.get('source_ids',[]):
                    row=c.execute('SELECT a.id internal_asset_id,a.text,p.source_ref external_source,p.parent_ids,p.kind FROM public_assets a LEFT JOIN asset_provenance p ON a.id=p.asset_id WHERE a.id=?',(key,)).fetchone()
                    if row:sources.append(dict(row))
                if not sources or len(sources)!=len(data['source_ids']):
                    c.execute("UPDATE jobs SET status='failed',error='Missing approved source' WHERE id=?",(job['id'],))
                    return None
                data['sources']=sources
            c.execute("UPDATE jobs SET status='running' WHERE id=?",(job['id'],))
            if data.get('intent')=='review':
                data['text']='仅输出审稿意见，按原句、问题、证据依据、修改建议组织，标明无法核验处。'+data['text']
            elif data.get('previous_draft'):
                data['text']='根据本轮要求修改 previous_draft，输出完整新稿，保留未要求修改的部分。'+data['text']
            return dict(id=job['id'],payload=data)
        elif req['action']=='finish':
            row=workflow.job(c,req['id'])
            if row and row['role']==role and 'workflow' in json.loads(row['payload']):
                if row['status']=='running':workflow.complete(c,row['id'],req.get('result'),req.get('error'))
                return True
            status='failed' if req.get('error') else 'awaiting_review'
            cur=c.execute("UPDATE jobs SET status=?,result=?,error=? WHERE id=? AND role=? AND status='running'",
                          (status,req.get('result'),req.get('error'),req['id'],role))
            if cur.rowcount!=1:raise ValueError()
        else: raise ValueError()
    return True
