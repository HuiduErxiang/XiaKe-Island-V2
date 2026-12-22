"""Private extractive metadata and hybrid retrieval. Run in the index directory."""
import os
os.environ['OPENBLAS_NUM_THREADS']='2'
os.environ['OMP_NUM_THREADS']='2'
import json, logging, re, sqlite3, sys
import joblib, numpy as np, jieba
from sklearn.feature_extraction.text import TfidfVectorizer, ENGLISH_STOP_WORDS
from sklearn.decomposition import TruncatedSVD
from sklearn.preprocessing import normalize

jieba.setLogLevel(logging.ERROR)
jieba.dt.tmp_dir=os.getcwd()
stop=ENGLISH_STOP_WORDS.union('et al doi www org http https com pdf fig table vol author 作者 研究 中的 进行 可以 以及 对于 其中 分别 临床 患者 结果 相关 参考文献'.split())
def tokens(text):
    for tok in re.findall(r'[a-zA-Z][a-zA-Z0-9-]+|[一-鿿]{2,}',text.lower()):
        for word in (jieba.cut(tok,HMM=False) if tok[0]>='一' else [tok]):
            if len(word)>1 and word not in stop: yield word

def build(db):
    if db.execute("select count(*) from documents where status!='pending'").fetchone()[0]!=len(json.load(open('files.json'))):
        raise ValueError('Incomplete inventory')
    rows=db.execute('select id,sha,page,body from chunks order by sha,page,part').fetchall()
    tf=TfidfVectorizer(analyzer=tokens,min_df=2,max_features=40000,sublinear_tf=True,dtype=np.float32)
    x=tf.fit_transform(r[3] for r in rows)
    print('tfidf',x.shape,flush=True)
    model=TruncatedSVD(128,n_iter=4,random_state=42)
    vectors=normalize(model.fit_transform(x))
    terms=tf.get_feature_names_out()
    groups={}
    for i,(_,h,_,_) in enumerate(rows): groups.setdefault(h,[]).append(i)
    db.execute('create table if not exists metadata(sha text primary key references documents, data text)')
    with db:
        for h,idx in groups.items():
            weights=np.asarray(x[idx].mean(axis=0)).ravel()
            tags=[str(terms[j]) for j in weights.argsort()[::-1][:10] if weights[j]>0]
            center=vectors[idx].mean(axis=0)
            best=idx[int((vectors[idx] @ center).argmax())]
            first=' '.join(rows[i][3] for i in idx[:4])
            title=db.execute('select title from sources where sha=?',(h,)).fetchone()[0]
            kind=next((k for k,p in [('指南或共识','指南|共识|guideline|consensus'),('综述','综述|systematic review|meta.analysis'),('研究','研究|trial|randomized|methods'),('会议','会议|摘要集|conference')] if re.search(p,title+' '+first,re.I)),'待分类')
            data=dict(tags=tags,type_hint=kind,doi_candidates=re.findall(r'10\.\d{4,9}/[-._;()/:A-Za-z0-9]+',first)[:3],
                      representative_chunk=rows[best][0],page=rows[best][2],excerpt=rows[best][3][:320],review='pending')
            db.execute('insert or replace into metadata values(?,?)',(h,json.dumps(data,ensure_ascii=False)))
    joblib.dump((tf,model,vectors,np.array([r[0] for r in rows])),'vectors.tmp')
    os.replace('vectors.tmp','vectors.joblib')
    print('indexed',vectors.shape,len(groups))

def query(db,text):
    if db.execute("select 1 from sqlite_master where name='embeddings'").fetchone():
        tf,model=joblib.load(db.execute("select value from settings where key='model'").fetchone()[0])
        ids,blobs=zip(*db.execute('select chunk_id,vector from embeddings order by chunk_id'))
        vectors=np.frombuffer(b''.join(blobs),dtype='<f4').reshape(len(ids),128)
    else:
        tf,model,vectors,ids=joblib.load('vectors.joblib')
    vec=normalize(model.transform(tf.transform([text])))[0]
    scores=vectors@vec
    ranks={}
    if np.any(vec):
        for n,i in enumerate(np.argsort(-scores)[:100]):
            if scores[i]>0: ranks[int(ids[i])]=1/(60+n)
    if len(text)>=3:
        hits=db.execute('select rowid from search where search match ? order by rank limit 100',('"'+text.replace('"','""')+'"',))
    else:
        hits=db.execute('select id from chunks where instr(body,?)>0 limit 100',(text,))
    for n,(key,) in enumerate(hits): ranks[key]=ranks.get(key,0)+1/(60+n)
    seen=set()
    for key in sorted(ranks,key=ranks.get,reverse=True):
        h,i,title,page,body=db.execute('select sha,cang_id,title,page,body from chunks join sources using(sha) where chunks.id=?',(key,)).fetchone()
        if h in seen: continue
        seen.add(h)
        print(json.dumps(dict(id=i,title=title,page=page,chunk=key,text=body),ensure_ascii=False))
        if len(seen)==5:break

if __name__=='__main__':
    db=sqlite3.connect('file:library.sqlite?mode=rw' if sys.argv[1:]==['--build'] else 'file:/var/lib/cang-v2/藏经阁v2.sqlite?mode=ro',uri=True)
    if sys.argv[1:]==['--build']: build(db)
    elif len(sys.argv)==2 and sys.argv[1].strip(): query(db,sys.argv[1])
    else: raise SystemExit('Pass --build or a search phrase')
