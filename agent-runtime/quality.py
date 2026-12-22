"""Page quality checks and conservative quote matching."""
import re
from difflib import SequenceMatcher

def garbled(text):
    compact = ''.join(text.split())
    if not compact:
        return True
    junk = len(re.findall(r'[\u2500-\u259f\ufffd\ue000-\uf8ff]', compact))
    words = len(re.findall(r'[一-鿿]|[a-zA-Z]{3,}', text))
    return junk >= max(5,len(compact)*.015) or (len(compact)>150 and words<5 and sum(not c.isalnum() for c in compact)>.38*len(compact))

def match(body, quote, fuzzy=False):
    if not isinstance(quote,str) or len(''.join(quote.split()))<12:
        return 'review',-1,''
    start=body.find(quote)
    if start>=0:return 'exact',start,quote
    positions=[i for i,ch in enumerate(body) if not ch.isspace()]
    clean=''.join(body[i] for i in positions)
    q=''.join(quote.split())
    i=clean.find(q)
    if i>=0:return 'spacing',positions[i],body[positions[i]:positions[i+len(q)-1]+1]
    if fuzzy and clean and len(q)<=500:
        block=SequenceMatcher(None,clean,q,autojunk=False).find_longest_match()
        if block.size>=6:
            i=max(0,block.a-block.b)
            return 'review',-1,body[positions[max(i-15,0)]:positions[min(i+len(q)+15,len(clean)-1)]+1]
    return 'review',-1,''

def pages_for(c,h):
    pages={}
    for n,part,body in c.execute('select page,part,body from chunks where sha=? order by page,part',(h,)):
        pages[n]=pages.get(n,'')[:part*700]+body
    return pages

def prepare(c,h):
    pages=pages_for(c,h)
    cached=dict(c.execute('select page,body from extraction_ocr where sha=?',(h,)))
    suspect=[n for n,b in pages.items() if garbled(b) and n not in cached]
    if suspect:
        import pymupdf,numpy as np
        from rapidocr_onnxruntime import RapidOCR
        engine=RapidOCR(intra_op_num_threads=1,inter_op_num_threads=1)
        with pymupdf.open(c.execute('select path from documents where sha=?',(h,)).fetchone()[0]) as pdf:
            for n in suspect:
                p=pdf[n-1]
                z=1850/max(p.rect.width,p.rect.height)
                pix=p.get_pixmap(matrix=pymupdf.Matrix(z,z),colorspace=pymupdf.csRGB,alpha=False)
                image=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,3)
                lines,_=engine(image[:,:,::-1].copy(),use_cls=False)
                if not lines or sum(x[2] for x in lines)/len(lines)<.75:
                    raise ValueError('OCR requires review')
                body=' '.join(x[1] for x in lines)
                if garbled(body):raise ValueError('Unreadable OCR')
                with c:c.execute('insert or ignore into extraction_ocr values(?,?,?)',(h,n,body))
                cached[n]=body
    pages.update(cached)
    if not pages or any(garbled(b) for b in pages.values()):raise ValueError('Review pages before extraction')
    return dict(sorted(pages.items()))
