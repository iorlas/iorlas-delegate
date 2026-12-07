"""Generic MCP Apps bridge. No application data, routing, or network polling."""

import json
from typing import Any

MIME = "text/html;profile=mcp-app"
BRIDGE = r"""<script>
const root=document.getElementById('root'), wrapper=document.getElementById('wrapper');
const pending=new Map();let serial=0,ready=false,lastSize='';
function notify(method,params){parent.postMessage({jsonrpc:'2.0',method,params},'*');}
function rpc(method,params){
  return new Promise((resolve,reject)=>{
    const id=++serial, timeout=setTimeout(()=>{pending.delete(id);reject(Error(method+' timed out'));},7000);
    pending.set(id,{resolve,reject,timeout});parent.postMessage({jsonrpc:'2.0',id,method,params},'*');
  });
}
function size(){
  const params={width:wrapper.offsetWidth,height:wrapper.offsetHeight}, key=JSON.stringify(params);
  if(ready&&key!==lastSize){lastSize=key;notify('ui/notifications/size-changed',params);}
}
function paint(html){root.innerHTML=html;requestAnimationFrame(size);}
addEventListener('message',e=>{
  if(e.source!==parent||e.data?.jsonrpc!=='2.0')return;
  const m=e.data,p=pending.get(m.id);
  if(p){pending.delete(m.id);clearTimeout(p.timeout);m.error?p.reject(Error(m.error.message)):p.resolve(m.result);}
  else if(m.method==='ui/notifications/tool-result'){
    const html=m.params?._meta?.[META_KEY];if(typeof html==='string')paint(html);
  }else if(['ping','ui/resource-teardown'].includes(m.method)&&m.id!==undefined){
    parent.postMessage({jsonrpc:'2.0',id:m.id,result:{}},'*');
  }
});
new ResizeObserver(()=>requestAnimationFrame(size)).observe(wrapper);
if(!LOCAL)rpc('ui/initialize',{protocolVersion:'2026-01-26',appInfo:{name:APP_NAME,version:'0.1.0'},
  appCapabilities:{availableDisplayModes:['inline','fullscreen']}}).then(()=>{
    notify('ui/notifications/initialized',{});ready=true;size();
  }).catch(e=>{document.getElementById('notice').textContent=e.message;});
</script>"""


def script_value(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def shell(template: str, fragment: str, *, local: bool = False, meta_key: str, app_name: str) -> str:
    config = (
        "<script>const LOCAL="
        + script_value(local)
        + ", META_KEY="
        + script_value(meta_key)
        + ", APP_NAME="
        + script_value(app_name)
        + ";</script>"
    )
    return template.replace("<!--BRIDGE-->", config + BRIDGE).replace("<!--SNAPSHOT-->", fragment)
