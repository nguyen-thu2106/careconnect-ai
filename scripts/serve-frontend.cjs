// Native production static server + same-origin proxy. No npm dependencies.
const http=require('node:http'),fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'../frontend/dist');
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.svg':'image/svg+xml','.png':'image/png','.ico':'image/x-icon'};
const headers={'X-Content-Type-Options':'nosniff','Referrer-Policy':'same-origin','X-Frame-Options':'DENY','Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"};
function createServer(){
 return http.createServer((req,res)=>{
  const host=req.headers.host;
  if(!['127.0.0.1:5173','localhost:5173'].includes(host)){res.writeHead(400,headers);return res.end('Invalid host');}
  let pathname;
  try{pathname=decodeURIComponent(new URL(req.url,'http://127.0.0.1:5173').pathname);}catch{res.writeHead(400,headers);return res.end('Invalid path');}
  if(pathname.startsWith('/api/')||pathname==='/health'||pathname.startsWith('/health/')){
   const upstream=http.request({hostname:'127.0.0.1',port:8000,path:req.url,method:req.method,headers:{...req.headers,host}},reply=>{res.writeHead(reply.statusCode,{...reply.headers,...headers,'Cache-Control':'no-store'});reply.pipe(res);});
   upstream.setTimeout(120000,()=>upstream.destroy());
   upstream.on('error',()=>{if(!res.headersSent)res.writeHead(502,{...headers,'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify({detail:{code:'backend_unavailable',message:'Backend chưa sẵn sàng.'}}));});
   req.on('aborted',()=>upstream.destroy());req.pipe(upstream);return;
  }
  if(!['GET','HEAD'].includes(req.method)){res.writeHead(405,{...headers,Allow:'GET, HEAD'});return res.end();}
  // Serve build assets only. Never expose workspace files or SPA-fallback secret paths.
  if(pathname==='/'||pathname==='/index.html')pathname='/index.html';
  if(!/^\/(?:index\.html|vite\.svg|assets\/[A-Za-z0-9_.-]+)$/.test(pathname)){res.writeHead(404,headers);return res.end('Not found');}
  const file=path.resolve(root,'.'+pathname);
  if(!file.startsWith(root+path.sep)){res.writeHead(404,headers);return res.end();}
  fs.stat(file,(error,stat)=>{
   if(error||!stat.isFile()){res.writeHead(404,headers);return res.end('Not found');}
   res.writeHead(200,{...headers,'Content-Type':types[path.extname(file)]??'application/octet-stream','Content-Length':stat.size,'Cache-Control':pathname.startsWith('/assets/')?'public, max-age=31536000, immutable':'no-cache'});
   if(req.method==='HEAD')return res.end();
   const stream=fs.createReadStream(file);stream.on('error',()=>res.destroy());stream.pipe(res);
  });
 });
}
if(require.main===module){if(!fs.existsSync(path.join(root,'index.html')))throw new Error('Build frontend first: npm run build');createServer().listen(5173,'127.0.0.1',()=>console.log('CareConnect production frontend: http://127.0.0.1:5173'));}
module.exports={createServer};
