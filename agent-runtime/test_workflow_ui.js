// Exercise both page scripts with in-memory response fixtures only.
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict')
const w={thread:'t',rev:2,kind:'standard_chain',steps:['evidence','planning','writing','drafting','quality','delivery'],pos:0,active:{evidence:'e'},status:'review',brief:'主题',history:['e'],labels:{evidence:'证据收集'},versions:[{id:'e',version:1,stage:'evidence',result:'测试证据',status:'review',evidence:[]}]}
const item={id:'i',message:'/standard_chain 主题',intent:'workflow',result:'启动',status:'answered',thread:'t',title:'测试'}
class El{
 constructor(){this.children=[];this.style={};this.classList={add(){},remove(){},toggle(){}};this.value=''}
 append(e){this.children.push(e)}
 insertAdjacentHTML(){}
 replaceChildren(){this.children=[]}
 all(){return [this,...this.children.flatMap(x=>x.all())]}
}
async function run(page){
 const html=fs.readFileSync(page+'.html','utf8')
 const nodes=Object.fromEntries([...html.matchAll(/ id="([^"]+)"/g)].map(m=>[m[1],new El()]))
 const calls=[]
 const ctx={document:{getElementById:id=>nodes[id],createElement:()=>new El(),querySelectorAll:()=>[]},location:{pathname:'/jarvis/',hash:'#t',search:'?thread=t'},history:{replaceState(){}},URLSearchParams,URL,Blob,innerWidth:1280,clearTimeout(){},setTimeout(){},fetch:async(url,opt)=>{calls.push({url,opt});return {ok:true,json:async()=>url==='chat'?{thread:'t'}:{items:[item],workflow:w}}}}
 vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],ctx)
 await new Promise(r=>setImmediate(r))
 if(page==='index'){
 assert.equal(nodes.boundlink.href,'workflow?thread=t')
 const button=nodes.flow.all().find(e=>e.textContent==='确认继续')
 assert(button);button.onclick()
 await new Promise(r=>setImmediate(r))
 const post=JSON.parse(calls.find(c=>c.url==='chat').opt.body)
 assert.equal(post.revision,2);assert.equal(post.thread,'t');assert.equal(post.message,'确认继续')
 }else{
 assert.equal(nodes.track.children.length,6);assert.equal(nodes.body.textContent,'测试证据')
 assert.equal(nodes.back.href,'./#t');assert(calls.every(c=>!c.opt.method))
 }
}
Promise.all(['index','workflow'].map(run)).then(()=>console.log('PASS'))
