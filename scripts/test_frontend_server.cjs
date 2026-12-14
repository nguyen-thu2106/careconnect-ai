const {test}=require('node:test');const assert=require('node:assert/strict');const http=require('node:http');
const {createServer}=require('./serve-frontend.cjs');
test('native static serving denies secrets/traversal and forwards cookie-protected API',async()=>{
 const server=createServer();await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const get=(path,method='GET',host='127.0.0.1:5173')=>new Promise((resolve,reject)=>{const req=http.request({hostname:'127.0.0.1',port:server.address().port,path,method,headers:{host}},r=>{let body='';r.on('data',d=>body+=d);r.on('end',()=>resolve({status:r.statusCode,headers:r.headers,body}));});req.on('error',reject);req.end();});
 try{
  const home=await get('/');assert.equal(home.status,200);assert.ok(home.headers['content-security-policy']);assert.equal(home.headers['cache-control'],'no-cache');
  for(const path of ['/.env','/%2e%2e/.env','/backend/app/main.py','/package.json','/assets/../../.env','/assets/missing.js'])assert.equal((await get(path)).status,404,path);
  assert.equal((await get('/%ZZ')).status,400);assert.equal((await get('/','POST')).status,405);assert.equal((await get('/','GET','untrusted.example')).status,400);
  const head=await get('/','HEAD');assert.equal(head.status,200);assert.equal(head.body,'');
  const asset=home.body.match(/src="(\/assets\/[^"]+)"/)[1];const js=await get(asset);assert.equal(js.status,200);assert.match(js.headers['cache-control'],/immutable/);
  const privateResponse=await get('/api/v1/admin/overview');assert.equal(privateResponse.status,401);assert.match(privateResponse.headers['cache-control'],/no-store/);
 }finally{await new Promise(r=>server.close(r));}
});
