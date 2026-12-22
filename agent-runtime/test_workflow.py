import io,sqlite3,tempfile,zipfile
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree
import cang,conversations,workflow
def test_workflow():
 with tempfile.TemporaryDirectory() as folder,patch.object(cang,'DB',Path(folder)/'db'):
    with sqlite3.connect(cang.DB) as c:
        workflow.init(c)
        c.executescript("""
            CREATE TABLE jobs(id text primary key,role,payload,status,result,error,created);
            CREATE TABLE assets(id,job_id,title,text,analysis,created,scope);
            CREATE VIEW public_assets AS SELECT * FROM assets WHERE scope='public';
            CREATE TABLE asset_provenance(asset_id,source_ref,parent_ids,reviewer,kind);
        """)
    t=''
    def get():
        with cang.connect() as c:return workflow.view(c,t)
    def turn(m,**kw):
        nonlocal t
        with cang.connect() as c:
            d=dict(thread=t,message=m,revision=get()['rev'] if t else None)
            d.update(kw)
            t=conversations.send(c,d)['thread']
        return get()
    def reject(m,**kw):
        try:turn(m,**kw)
        except workflow.Conflict:return
        raise AssertionError(m)
    def claim(role='content'):return cang.queue(dict(role=role,action='claim'))
    def finish(j,text):
        cang.queue(dict(action='finish',role='material' if j['payload']['stage']=='evidence' else 'content',id=j['id'],result=text))
    w=turn('/standard_chain 测试',attachment='可靠来源')
    reject('/article 另一个')
    turn('暂停')
    assert not claim('material')
    turn('恢复运行')
    finish(claim('material'),'事实 **E1**')
    reject('继续',revision=w['rev'])
    turn('继续')
    finish(claim(),'大纲')
    turn('继续')
    finish(claim(),'编译')
    turn('继续')
    finish(claim(),'内容 [E2]')
    turn('继续')
    j=claim()
    with patch('dialogue.ask',return_value={'verdict':'PASS'}):
        try:workflow.review(j['payload'])
        except workflow.dialogue.Unavailable:pass
        else:raise AssertionError('missing review allowed')
    with patch('dialogue.ask',return_value={'verdict':'PASS','report':'通过'}):
        finish(j,workflow.review(j['payload']))
    assert get()['status']=='blocked'
    reject('继续')
    turn('返工第4步：改引用')
    w=turn('确认返工')
    assert 'quality' not in w['active']
    finish(claim(),'新稿 [E1]')
    turn('继续')
    finish(claim(),'PASS\n通过')
    w=turn('继续')
    assert w['status']=='review' and '新稿' in w['versions'][-1]['result']
    with zipfile.ZipFile(io.BytesIO(workflow.document(w['versions'][-1]['result']))) as z:
        ElementTree.fromstring(z.read('word/document.xml'))
    turn('确认完成')
    turn('确认归档 审核员')
    reject('确认归档 审核员')
    original=w['active']['planning']
    turn('返工第2步：调整')
    turn('确认返工')
    finish(claim(),'大纲二')
    turn('恢复版本 '+original)
    restored=turn('确认恢复')
    assert restored['active']==dict(evidence=w['active']['evidence'],planning=original)
    with cang.connect() as c:assert len(conversations.history(c))==1
    t=''
    turn('/article')
    turn('主题',attachment='原文')
    finish(claim(),'观点 [E1]')
    turn('继续')
    j=claim()
    turn('暂停')
    finish(j,'PASS')
    assert get()['paused']
    turn('恢复运行')
    assert turn('继续')['status']=='completed'
    t=''
    turn('/article 测试',attachment='文献')
    j=claim()
    turn('取消工作流')
    reject('确认取消')
    assert get()['status']=='running'
    turn('确认取消此工作流')
    finish(j,'过期结果')
    assert get()['status']=='cancelled'
    turn('为啥取消了？')
    with patch('dialogue.ask',return_value={'action':'cancel','reply':'可以讨论。'}):
        assert turn('这篇文章怎么样？')['status']=='cancelled'
    turn('恢复工作流')
    assert turn('确认恢复工作流')['status']=='failed'
    turn('重试')
    finish(claim(),'新观点 [E1]')
    turn('取消工作流')
    turn('确认取消此工作流')
    turn('恢复工作流')
    assert turn('确认恢复工作流')['status']=='review'
    with patch('dialogue.ask',return_value={'action':'cancel','reply':'说明'}):
        assert not turn('为啥要取消？')['proposal']
    t=''
    turn('/article 测试',attachment='文献')
    claim()
    cang.queue(dict(role='content',action='recover'))
    assert get()['status']=='failed'
    turn('重试')
    assert claim()
if __name__=='__main__':
 test_workflow()
 print('PASS')
