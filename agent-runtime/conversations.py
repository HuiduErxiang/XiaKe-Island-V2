"""Conversation turns share the existing persistent jobs and approval flow."""
import json,re,time,uuid
import medical,dialogue,workflow

def history(c,thread=None):
    sql="""SELECT j.id,j.created,j.role,j.status,j.error,
      coalesce(json_extract(j.payload,'$.thread'),j.id) thread,
      coalesce(json_extract(j.payload,'$.message'),json_extract(j.payload,'$.text')) message,
      json_extract(j.payload,'$.intent') intent"""
    if thread:
        sql+=""",j.result,json_extract(j.payload,'$.medical') packet,
        json_extract(j.payload,'$.attachment_name') filename,a.text final"""
    sql+=' FROM jobs j LEFT JOIN public_assets a ON a.job_id=j.id WHERE json_extract(j.payload,"$.workflow") IS NULL'
    if thread:
        sql+=" AND coalesce(json_extract(j.payload,'$.thread'),j.id)=? ORDER BY j.created"
        return [dict(r) for r in c.execute(sql,(thread,))]
    rows=c.execute('SELECT thread,substr(message,1,55) title,created,status FROM ('+sql+') ORDER BY created')
    groups={}
    for r in rows:
        item=groups.setdefault(r['thread'],dict(r))
        item.update(created=r['created'],status=r['status'])
    return sorted(groups.values(),key=lambda x:-x['created'])

def send(c,d):
    def field(k,limit=4000):
        v=d.get(k,'')
        if not isinstance(v,str) or len(v)>limit or '\0' in v:raise ValueError()
        return v.strip()
    message=field('message',16000)
    attachment=field('attachment',110000)
    filename=field('filename',300)
    draft=field('draft',55000)
    source=field('source',500)
    asset=field('asset',60)
    thread=field('thread',60)
    mode=field('mode',20) or 'auto'
    if not message or mode not in ('auto','lookup','write','material','review'):raise ValueError()
    command=re.fullmatch(r'/(article|standard_chain)(?:\s+|$)(.*)',message,re.I|re.S)
    bound=workflow.load(c,thread) if thread else None
    if command or bound:return workflow.handle(c,d,bound,command)
    ident=str(uuid.uuid4())
    old=history(c,thread) if thread else []
    if thread and not old:raise ValueError()
    if old and old[-1]['status'] in ('pending','running'):raise ValueError('busy')
    prior=next((r for r in reversed(old) if r['role']=='content' and r['result'] and r['status']!='answered'),None)
    plan=None
    if mode=='auto':
        plan=dialogue.plan(old,message,bool(asset or attachment))
        mode=plan['action']
    brief=plan['brief'] if plan else message
    role='material' if mode=='material' else 'content'
    data=dict(thread=thread or ident,message=message,attachment_name=filename,intent=mode,
              external_source=source or filename or '未提供外部来源',source_ids=[],text=brief)
    status,result='pending',None
    if asset:
        if not c.execute('select 1 from public_assets where id=?',(asset,)).fetchone():raise ValueError()
        data['source_ids']=[asset]
    if plan and plan['follow'] and not attachment and not asset and old and old[-1]['intent']=='clarify':
        saved=json.loads(c.execute('select payload from jobs where id=?',(old[-1]['id'],)).fetchone()[0])
        attachment=saved.get('attached_text','')
        data['attachment_name']=saved.get('attachment_name','')
        data['external_source']=saved.get('external_source','')
        if saved.get('source_ids'):
            asset=saved['source_ids'][0]
            data['source_ids']=[asset]
    if mode in ('clarify','chat'):
        status,result='answered',plan['reply']
        if attachment:data['attached_text']=attachment
    elif mode=='material':
        data['text']=attachment or message
    else:
        if attachment:data['attached_text']=attachment
        follow=bool(re.search('刚才|上文|上面|上述|上一|改成|改写|再写|这篇|这段|第.段|出处|出自哪里|缩短|精简|扩写|润色|继续|基于此|据此|增加|删掉|补充|换个|压缩|调整|重写|^写一|^审稿',message))
        if plan:follow=plan['follow']
        if prior and follow and mode!='lookup' and not attachment and not asset:
            data['previous_draft']=draft or prior['final'] or prior['result'].split('\n\n引用原文')[0]
            data['previous_turn']=prior['id']
        if old and follow:data['context']=[r['message'][:600] for r in old[-4:]]
        previous=next((r for r in reversed(old) if r['packet']),None)
        if not asset and not attachment:
            query=(plan and plan['query']) or brief
            if plan and follow and mode in ('review','write') and previous and previous['intent']=='ideas' and old[-1]['id']==previous['id']:
                # Keep the citation numbers used in the numbered suggestions.
                selected=json.loads(c.execute('SELECT payload FROM jobs WHERE id=?',(previous['id'],)).fetchone()[0])
                query=selected['query']
                data['topic_options']=previous['result']
            packet=medical.retrieve(c,query)
            if previous and follow and not (plan and plan['query']) and not re.search('换个主题|换个话题|另一个主题',message) and (not packet['evidence'] or re.search('刚才|上文|上面|上述|上一|这篇|出处|出自哪里',message)):
                prev=c.execute('SELECT payload FROM jobs WHERE id=?',(previous['id'],)).fetchone()
                prev=json.loads(prev[0])
                query=prev.get('query',prev['text'])[:2500]+' '+message
                packet=medical.retrieve(c,query)
            if packet['evidence']:
                data.update(medical=packet,query=query,source_ids=list(dict.fromkeys(e['asset'] for e in packet['evidence'])))
        if mode=='ideas' and (attachment or asset):
            data['text']='仅根据所附材料给出两到三个编号选题和切入点，不写正文。'+brief
        elif mode=='ideas' and data.get('medical'):
            status,result='answered',dialogue.ideas(brief,data['medical'])
        elif mode=='lookup':
            status='answered'
            ev=data.get('medical',{}).get('evidence',[])
            result=f"找到 {len(data['source_ids'])} 篇相关文献，筛出 {len(ev)} 条引文。" if ev else '没有匹配的可用证据，请补充药物、疾病或研究名称。'
        elif not data.get('medical') and not asset and not attachment and prior and follow:
            prev=json.loads(c.execute('select payload from jobs where id=?',(prior['id'],)).fetchone()[0])
            if prev.get('attached_text'):data['attached_text']=prev['attached_text']
            elif not prev.get('medical'):data['source_ids']=prev.get('source_ids',[])
        if status=='pending' and not (data['source_ids'] or data.get('attached_text')):
            status='answered'
            result='还缺少可引用资料。请补充具体疾病、药物或研究名，也可以上传文档或选择已归档素材。'
    # Never hold SQLite's writer lock during network requests.
    c.execute('BEGIN IMMEDIATE')
    if thread:
        if workflow.load(c,thread):raise workflow.Conflict('此对话已启动工作流。')
        latest=history(c,thread)[-1]
        if (latest['id'],latest['status'])!=(old[-1]['id'],old[-1]['status']):raise ValueError('busy')
    c.execute('insert into jobs values(?,?,?,?,?,NULL,?)',(ident,role,json.dumps(data,ensure_ascii=False),status,result,time.time()))
    return {'thread':data['thread'],'id':ident}
