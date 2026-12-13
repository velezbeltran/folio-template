const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert');
function read(s){return fs.readFileSync(s,'utf8')}
function load(s){
 let html=read(s);
 const els={};let el=(id)=>els[id]??={scrollIntoView(){},textContent:'',innerHTML:''};
 const context={document:{getElementById:el, addEventListener(){}, querySelector:el,body:{classList:{add(){},remove(){}}}},window:{scrollTo(){},print(){}}};
 const script=html.match(/<script>([\s\S]+)<\/script>/)[1];
 vm.createContext(context);vm.runInContext(script,context);return{ctx:context,el,go:(a)=>context.act(a),show:()=>el('app').innerHTML};
}
for(let name of ['least-squares','spanish']){
 const b=load('dist/'+name+'.html');assert(b.show().includes('<article>'));assert(!b.el('printed').innerHTML.includes('history.jsonl'));
}
for(let variant of ['solve','hint']){
 let b=load('dist/demo/index.html');assert(b.show().includes('Which coefficient vectors'));
 b.go(variant);assert(b.show().includes('Review proposed edit'));b.go('preview');assert(b.show().includes('Accept edit'));
 b.go('toggle');assert(b.show().includes('Suppose the columns'));b.go('toggle');
 b.go(variant==='solve'?'accept':'delay'); b.go('progress');assert(b.show().includes(variant==='solve'?'Derived the entire family':'asked for a hint'));b.go('study');b.go('later');assert(b.show().includes('Six weeks ago'));b.go('answer');assert(b.show().includes('constraint'));b.go('book');assert(b.show().includes(variant==='solve'?'The fit averages':'Suppose the columns'));b.go('restart');assert(b.show().includes('Choose a sample reply'));
}
console.log('Both reading editions and both branches of the guided example passed.');
