import json,re,socketserver,os,shutil
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from cang import connect
from quality import match

DOCS="""SELECT a.id,a.title,d.status,d.pages,x.run,x.status extraction
FROM assets a JOIN documents d USING(sha)
LEFT JOIN extractions x ON x.run=(SELECT run FROM extractions WHERE asset_id=a.id
AND status='pending_review' ORDER BY started DESC LIMIT 1)
WHERE a.scope='private'"""
def page(c,h,n):
    row=c.execute('select body from extraction_ocr where sha=? and page=?',(h,n)).fetchone()
    if row:return row[0],'OCR'
    text=''
    for part,body in c.execute('select part,body from chunks where sha=? and page=? order by part',(h,n)):
        text=text[:part*700]+body
    kind=c.execute('select status from documents where sha=?',(h,)).fetchone()[0]
    return text,'OCR' if kind=='ocr_pending_review' else '文本层'

class Handler(BaseHTTPRequestHandler):
    def address_string(self):return "local"
    def allowed(self):
        if self.headers.get('Host')!='127.0.0.1:8766' or self.headers.get('Sec-Fetch-Site')=='cross-site':
            self.send_error(403)
            return False
        return True

    def reply(self,data,kind='application/json'):
        if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header('Content-Type',kind+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','no-referrer')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.allowed():return
        url=urlsplit(self.path)
        if url.path=='/':return self.reply(Path(__file__).with_name('review.html').read_bytes(),'text/html')
        with connect() as c:
            if url.path=='/docs':
                return self.reply([dict(r) for r in c.execute(DOCS+' ORDER BY x.run IS NULL,a.title')])
            key=parse_qs(url.query).get('id',[''])[0]
            doc=c.execute(DOCS+' AND a.id=?',(key,)).fetchone()
            if not doc:return self.send_error(404)
            h,path=c.execute('select sha,path from documents join assets using(sha) where id=?',(key,)).fetchone()
            if url.path=='/pdf':
                root=Path('/root/huidu/ai-awesome-material-platform/backend/uploads')
                try:rel=Path(path).relative_to(root)
                except ValueError:return self.send_error(404)
                pdf=(Path('/run/cang-pdfs')/rel).resolve()
                if not pdf.is_relative_to('/run/cang-pdfs') or pdf.suffix.lower()!='.pdf' or not pdf.is_file():return self.send_error(404)
                self.send_response(200)
                self.send_header('Content-Type','application/pdf')
                self.send_header('Cache-Control','no-store')
                self.send_header('Content-Length',str(pdf.stat().st_size))
                self.end_headers()
                with pdf.open('rb') as f:shutil.copyfileobj(f,self.wfile)
                return
            if url.path!='/detail':return self.send_error(404)
            result=dict(doc)
            result['metadata']=next((json.loads(r[0]) for r in c.execute('select data from metadata where sha=?',(h,))),{})
            if doc['run']:
                obj=json.loads(c.execute('select result from extractions where run=?',(doc['run'],)).fetchone()[0])
                for i,e in enumerate(obj['evidence']):
                    body,kind=page(c,h,int(e['page']))
                    state,pos,snip=match(body,e['quote'],True)
                    e.update(state=state,kind=kind,snippet=snip)
                    last=c.execute('select decision,reviewer,note from review_events where run=? and ordinal=? order by id desc limit 1',(doc['run'],i)).fetchone()
                    if last:e.update(dict(last))
                result['data']=obj
            return self.reply(result)

    def do_POST(self):
        if not self.allowed():return
        if self.path!='/review' or self.headers.get('X-Review')!='1':return self.send_error(403)
        try:
            size=int(self.headers.get('Content-Length',0))
            if not 0<size<16384:raise ValueError()
            d=json.loads(self.rfile.read(size))
            who=d['reviewer'].strip()
            note=d['note'].strip()
            if not who or d['decision'] not in ('通过','退回','待复核') or not note:raise ValueError()
            with connect() as c:
                cur=c.execute("""insert into review_events(run,ordinal,decision,reviewer,note)
                select run,ordinal,?,?,? from evidence where run=? and ordinal=?""",
                (d['decision'],who,note,d['run'],int(d['ordinal'])))
                if not cur.rowcount:raise ValueError()
        except (ValueError,TypeError,AttributeError,KeyError):return self.send_error(400)
        self.reply({'ok':True})

if __name__=='__main__':
    with connect() as c:
        c.execute("""create table if not exists review_events(id integer primary key,run text,ordinal integer,decision text,reviewer text,note text,created text default CURRENT_TIMESTAMP,foreign key(run,ordinal) references evidence(run,ordinal))""")
    sock=Path('/run/cang-review/http.sock')
    sock.unlink(missing_ok=True)
    socketserver.ThreadingUnixStreamServer(str(sock),Handler).serve_forever()
