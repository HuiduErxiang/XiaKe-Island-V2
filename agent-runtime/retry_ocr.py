import json, pymupdf, numpy as np
from rapidocr_onnxruntime import RapidOCR
from knowledge import run, connect
ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
c=connect()
h,path=c.execute("select sha,path from assets join documents using(sha) where id like '806bc926%'").fetchone()
pages={}
with pymupdf.open(path) as pdf:
    for p in pdf:
        z=1850/max(p.rect.width,p.rect.height)
        pix=p.get_pixmap(matrix=pymupdf.Matrix(z,z),colorspace=pymupdf.csRGB,alpha=False)
        image=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,3)
        lines,_=ocr(image[:,:,::-1].copy(),use_cls=False)
        pages[p.number+1]=' '.join(line[1] for line in lines)
        print(p.number+1,len(pages[p.number+1]),flush=True)
assert 'HER2' in ''.join(''.join(pages.values()).split()).upper()
with c:
    c.execute('create table if not exists extraction_ocr(sha text,page integer,body text,primary key(sha,page))')
    c.executemany('insert or replace into extraction_ocr values(?,?,?)',[(h,n,t) for n,t in pages.items()])
    c.execute("update extractions set status='garbled_input' where sha=? and json_array_length(result,'$.evidence')=0",(h,))
run('806bc926',pages)
