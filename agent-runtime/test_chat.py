import sqlite3,tempfile
from pathlib import Path
import cang,conversations
from unittest.mock import patch

from dialogue import plan as real_plan
@patch('dialogue.plan',side_effect=AssertionError('manual mode called model'))
def test_flow(_=None):
    with tempfile.TemporaryDirectory() as folder,patch.object(cang,'DB',Path(folder)/'db'):
        with sqlite3.connect(cang.DB) as c:
            conversations.workflow.init(c)
            c.executescript("""
            CREATE TABLE jobs(id primary key,role,payload,status,result,error,created);
            CREATE TABLE assets(id,job_id,title,text,analysis,created,scope);
            CREATE VIEW public_assets AS SELECT * FROM assets WHERE scope='public';
            CREATE TABLE asset_provenance(asset_id,source_ref,parent_ids,reviewer,kind);
            """)
        def send(**kw):
            with cang.connect() as c:return conversations.send(c,kw)
        def claim(role='content'):
            return cang.queue(dict(role=role,action='claim'))
        def finish(j,role='content'):
            cang.queue(dict(action='finish',role=role,id=j['id'],result='初稿'))
        with patch.object(cang.medical,'retrieve',return_value=dict(skill='测试',evidence=[dict(asset='test')])):
            j=send(mode='lookup',message='查找文献')
            assert not claim()
            send(mode='write',message='写一篇',thread=j['thread'])
            task=claim()
            assert task['payload']['medical']['skill']=='测试'
            finish(task)
            send(mode='write',message='改成患教稿',thread=j['thread'],draft='人工编辑版本')
            revised=claim()
            assert revised['payload']['previous_draft']=='人工编辑版本'
            finish(revised)
            assert cang.approve(revised['id'],'content','测试','终稿')
            assert not cang.approve(revised['id'],'content','测试','重复')
            with cang.connect() as c:
                assert len(conversations.history(c))==1
                assert conversations.history(c,j['thread'])[-1]['final']=='终稿'
        with patch('dialogue.ask',side_effect=[
            dict(action='clarify',reply='具体什么方向？'),
            dict(action='ideas',brief='胃癌科普',query='胃癌 科普',follow=True),
            dict(reply='1. 胃癌科普 [E1]'),
            dict(action='write',brief='胃癌科普文章',query='胃癌 科普',follow=True)
        ]),patch('dialogue.plan',real_plan),patch.object(cang.medical,'retrieve',return_value=dict(skill='患教稿',evidence=[dict(asset='test',ref='E1',title='标题',quote='原文')])):
            thread=send(message='我想写一篇胃病的文章')['thread']
            assert not claim()
            send(message='胃癌，给普通人看的公众号文章',thread=thread)
            assert not claim()
            send(message='选第一个',thread=thread)
            task=claim()['payload']
            assert task['text']=='胃癌科普文章' and 'E1' in task['topic_options']
        j=send(mode='material',message='整理这份资料',attachment='原始资料')
        assert claim('material')['payload']['text']=='原始资料'
        finish(j,'material')
        a=cang.approve(j['id'],'material','测试')
        send(mode='write',message='根据素材写作',asset=a)
        assert claim()['payload']['sources'][0]['text']=='原始资料'
if __name__=='__main__':
    test_flow()
    print('PASS')
