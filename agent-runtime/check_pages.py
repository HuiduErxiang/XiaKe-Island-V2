from cang import connect
from quality import pages_for,prepare,garbled,match
c=connect()
with c:
    c.execute("create table if not exists quality_checks(sha text primary key, pages text, status text)")
for h, in c.execute("select sha from documents where status='indexed'").fetchall():
    bad=[n for n,b in pages_for(c,h).items() if garbled(b)]
    if not bad:continue
    try:
        prepare(c,h)
        status='ocr_pending_review'
    except Exception as exc:
        status=type(exc).__name__
    with c:c.execute('insert or replace into quality_checks values(?,?,?)',(h,str(bad),status))
    print(status,len(bad),flush=True)
