import json, re, logging, signal, collections
from pypdf import PdfReader
logging.disable(logging.CRITICAL)
def expired(*args):
    raise TimeoutError()
signal.signal(signal.SIGALRM, expired)
files=json.load(open('files.json'))
seen=set()
counts=collections.Counter()
with open('profile.jsonl','w') as out:
    for ident,name,path,digest,size in files:
        if digest in seen: continue
        seen.add(digest)
        signal.alarm(12)
        try:
            pdf=PdfReader(path)
            pages=len(pdf.pages)
            text=' '.join(pdf.pages[n].extract_text() for n in sorted({0,pages//2}))
            zh=len(re.findall('[一-鿿]',text))
            lang='稀疏' if len(text.strip())<100 else '中文或混合' if zh>60 else '其他'
            kind=next((k for k,pat in [('指南','指南|共识|guideline|consensus'),('综述','综述|review|meta.analysis'),('研究','abstract|methods|randomized|研究|trial'),('演示','幻灯|培训|讲义|slides')] if re.search(pat,name+' '+text[:2000],re.I)),'待分类')
        except Exception as e:
            pages,lang,kind=0,'异常',type(e).__name__
        finally: signal.alarm(0)
        counts[lang,kind]+=1
        print(json.dumps([ident,pages,lang,kind]),file=out,flush=True)
print(counts)
