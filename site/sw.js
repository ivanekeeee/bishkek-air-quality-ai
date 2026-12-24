/* Keep the page and the last forecast for when the power or the internet is out. */
const CACHE="air-1",FILES=["./","forecast.json","manifest.webmanifest","icon-192.png"];
self.addEventListener("install",e=>{self.skipWaiting();e.waitUntil(caches.open(CACHE).then(c=>c.addAll(FILES)))});
self.addEventListener("activate",e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(n=>n!==CACHE&&n.startsWith("air-")).map(n=>caches.delete(n)))).then(()=>self.clients.claim())));
/* Newest copy first; after 5 seconds of a weak signal, show the saved one. */
self.addEventListener("fetch",e=>{const u=new URL(e.request.url);if(e.request.method!=="GET"||u.origin!==location.origin)return;
 const key=e.request.mode==="navigate"?"./":u.origin+u.pathname;
 const net=fetch(e.request).then(r=>{if(r.ok){const copy=r.clone();e.waitUntil(caches.open(CACHE).then(c=>c.put(key,copy)))}return r});
 net.catch(()=>{});
 const slow=new Promise(ok=>setTimeout(ok,5000)).then(()=>caches.match(key)).then(r=>r||net);
 e.respondWith(Promise.race([net,slow]).catch(()=>caches.match(key).then(r=>r||Response.error())))});
