"""Resume OCR in a private staging database, keeping the first release usable."""
import sqlite3,sys,time
import pymupdf
from rapidocr_onnxruntime import RapidOCR
import numpy as np
ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
db=sqlite3.connect('ocr.sqlite')
db.execute('create table if not exists scans(sha text,page integer,body text,confidence real,error text,primary key(sha,page))')
lib=sqlite3.connect('file:library.sqlite?mode=ro',uri=True)
docs=lib.execute("select sha,path,pages from documents where status='needs_ocr' order by pages").fetchall()
for h,path,n in docs:
    with pymupdf.open(path) as doc:
        for i in range(n):
            if db.execute('select 1 from scans where sha=? and page=?',(h,i+1)).fetchone(): continue
            start=time.monotonic()
            try:
                page=doc[i]
                z=1450/max(page.rect.width,page.rect.height)
                pix=page.get_pixmap(matrix=pymupdf.Matrix(z,z),colorspace=pymupdf.csRGB,alpha=False)
                data=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,3)
                lines,_=ocr(data[:,:,::-1].copy(),use_cls=False)
                lines=lines or []
                body=' '.join(x[1] for x in lines)
                score=sum(x[2] for x in lines)/max(len(lines),1)
                error=None
            except Exception as e:
                body,score,error='',0,type(e).__name__
            with db:db.execute('insert into scans values(?,?,?,?,?)',(h,i+1,body,score,error))
            if '--test' in sys.argv:
                print('page',i+1,'chars',len(body),'score',score,'seconds',time.monotonic()-start,error)
                raise SystemExit(1 if error else 0)
    print('completed',h[:10],n,flush=True)
