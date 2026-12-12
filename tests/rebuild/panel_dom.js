// Minimal DOM for the page's actual renderer: worker text must go through textContent.
class Node {
  constructor(tag) { this.tag=tag;this.children=[];this.dataset={};this.style={};this.scrollHeight=1;this.clientHeight=1; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren() { this.children=[]; }
  addEventListener() {}
  setAttribute(key,value) { this[key]=value; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  set innerHTML(value) { throw Error('unexpected markup insertion: '+value); }
}
const nodes=Object.fromEntries(['root','top','snapshot','session','fav','quota','notice','wrapper'].map(id=>[id,new Node('div')]));
const data=/*DATA*/;
nodes.snapshot.textContent=JSON.stringify(data);
const sidebar=new Node('small');sidebar.parentElement=new Node('button');
sidebar.parentElement.dataset={state:data.rows[0].state,select:data.rows[0].session_id};
sidebar.dataset={at:data.rows[0].created_at,h:data.rows[0].harness+'/'+data.rows[0].model};
nodes.root.querySelectorAll=selector=>selector==='aside small[data-at]'?[sidebar]:[];
const document={getElementById:id=>nodes[id],createElement:tag=>new Node(tag),querySelector:()=>null,hidden:false};
const location={hash:'',pathname:'/'},history={replaceState(){}},navigator={clipboard:{writeText(){return Promise.resolve();}}};
function setInterval() {return 1;}
function addEventListener() {}
function clearInterval() {}
