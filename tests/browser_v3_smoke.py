from pathlib import Path
import tempfile, subprocess, os, threading, json
from brand_intake.web import LocalServer, handler
from brand_intake.workspace import Workspace
from brand_intake.model_client import ModelReply
class Scripted:
    model='offline UI test'
    def complete(self,system,user):
        if system.startswith("你是品牌访谈员的选项编辑"):
            return ModelReply(json.dumps({"choices":json.loads(user)["existing"]}))
        if system.startswith("你整理商家自定义回答"):
            return ModelReply('{"text":"早起现做"}')
        if "行业分类员" in system:
            return ModelReply('{"choices":["家具零售"]}')
        if "事实审核员" in system:
            if "早起现做" in user:
                return ModelReply('{"status":"valid","text":"早起现做","evidence":"早起现做"}')
            return ModelReply('{"status":"empty","text":""}')
        if "资料审核员" in system:
            return ModelReply('{"meaningful":true}')
        r=json.loads(user)
        field=next(iter(r['remaining']))
        choices=['包子','豆浆'] if field=='main_products' else ['当天制作','外送']
        answer={'question':{'field':field,'text':'希望大家如何评价你们？' if field=='brand_positioning' else r['remaining'][field]+'？','choices':choices}}
        return ModelReply(json.dumps(answer,ensure_ascii=False),model=self.model)
def wrapped(ws):
    class Instrumented(handler(ws)):
        def send(self,status,payload,mime="application/json"):
            if self.path=='/app.js':
                payload=(payload.decode()+r"""
async function audit(){
 for(let i=0;i<100&&!document.querySelector('#name');i++)await new Promise(r=>setTimeout(r,100));
 if(!document.querySelector('#name'))throw Error('intro missing');
 const set=(k,v)=>{const el=document.querySelector('#'+k);el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}));};
 set('name','测试早餐');set('industry','早餐店');set('address','测试路');
 const click=async(k)=>{let b=document.querySelector('[data-a="'+k+'"]');if(!b)throw Error('missing '+k);b.click();for(let i=0;i<100&&working;i++)await new Promise(r=>setTimeout(r,50));};
 set('industry','卖家具');
 for(let i=0;i<70&&document.querySelector('#industry').value!=='家具零售';i++)await new Promise(r=>setTimeout(r,60));
 if(document.querySelector('#industry').value!=='家具零售')throw Error('industry recognition');
 set('industry','早餐店');
 await click('begin');
 for(let i=0;i<100&&!document.querySelector('.choice');i++)await new Promise(r=>setTimeout(r,100));
 if(!document.querySelector('.choice'))throw Error('question missing '+document.body.innerText);
 set('text','啊啊啊啊啊啊');await click('choose');
 document.querySelectorAll('.choice')[1].click();
 await new Promise(r=>setTimeout(r,50));
 await click('submit');
 if(document.querySelector('.answers'))throw Error('answer shown during interview');
 if(!document.body.innerText.includes('自定义'))throw Error('custom label');
 if(document.querySelector('[data-a=confirm-value],[data-a=history]'))throw Error('unexpected control');
 if(!document.querySelector('[data-a=choose]'))throw Error('missing second question');
 set('text','早起现做');await click('submit');
 for(let i=0;i<4;i++)await click('skip');
 if(document.querySelectorAll('.summary .item').length!==9||!document.querySelector('.summary').innerText.includes('包子、豆浆'))throw Error('preview grouping');
 if(!document.querySelector('.summary').innerText.includes('早起现做'))throw Error('custom answer missing');
 if(document.querySelector('.summary')?.innerText.includes('啊啊'))throw Error('noise in preview');
 if(!document.querySelector('.summary')||!document.body.innerText.includes('包子'))throw Error(document.body.innerText);
 if(document.querySelector('[data-a=edit-value],[data-a=remove-value],[data-a=share-field],[data-a=finish],[data-a=preview]'))throw Error('preview actions');
 await click('edit-all');
 if(!document.querySelector('[data-a=remove-value]'))throw Error('edit actions missing '+document.body.innerText);
 await click('edit-basic');set('basic-value','测试早点');await click('save-basic');
 await click('edit-value');set('value','菜包');await click('save-value');
 await click('summary');
 if(!document.body.innerText.includes('菜包')||!document.body.innerText.includes('测试早点'))throw Error(document.body.innerText);
 await click('edit-all');await click('remove-value');
 await click('clear-basic');await click('delete-basic');await click('summary');
 if(document.querySelector('.summary').innerText.includes('菜包')||document.querySelector('.summary').innerText.includes('测试早点'))throw Error('delete failed');
 console.log('BROWSER_V3_PASS','ok');
}
audit().catch(e=>console.log('BROWSER_V3_FAIL',e.stack));
""").encode()
            return super().send(status,payload,mime)
    return Instrumented
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, tempfile.TemporaryDirectory(dir=Path.cwd().parent/'work' if (Path.cwd().parent/'work').is_dir() else Path.cwd()) as data:
    ws=Workspace(Path(data),client=Scripted(),mode='offline')
    with LocalServer(('127.0.0.1',0),wrapped(ws)) as server:
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        try:
            args=[r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe','--headless=new','--disable-extensions','--disable-background-networking','--disable-sync','--no-first-run','--no-default-browser-check','--disable-gpu','--disable-component-update','--disable-default-apps','--enable-logging=stderr','--user-data-dir='+tmp,'--virtual-time-budget=5000','--dump-dom','http://127.0.0.1:%d/'%server.server_port]
            res=subprocess.run(args,capture_output=True,timeout=35,creationflags=subprocess.CREATE_NO_WINDOW)
            logs=res.stderr.decode('utf8','replace');print('\n'.join(x for x in logs.splitlines() if 'CONSOLE' in x))
            assert 'BROWSER_V3_PASS' in logs, (res.returncode,res.stdout.decode('utf8','replace')[-1200:])
        finally:server.shutdown();t.join(3)
