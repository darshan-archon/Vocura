// Network only, including documents and API calls. No stored private responses.
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()))
self.addEventListener('fetch', event => {
  if (event.request.mode !== 'navigate' || event.request.method !== 'GET') return
  const url = new URL(event.request.url)
  if (url.origin !== self.location.origin || !['/','/staff','/wall'].includes(url.pathname)) return
  event.respondWith(fetch(event.request).catch(() => new Response(
    '<meta name="viewport" content="width=device-width"><title>Vocura offline</title><main style="font:18px system-ui;color:#14213d;margin:12%"><h1>Vocura is offline</h1><p>Reconnect to call or check an appointment. Verify any pending changes before trying again.</p><a href="/">Retry reception</a> · <a href="/staff">Staff desk</a></main>',
    {status:503,headers:{'Content-Type':'text/html;charset=UTF-8','Cache-Control':'no-store'}})))
})
const VISIT = {
  'visit-soon':{en:'You have a hospital visit in the next 24 hours. Open Vocura to see the time.',hi:'अगले 24 घंटे में आपकी अस्पताल की विज़िट है। समय देखने के लिए Vocura खोलें।'},
  'visit-changed':{en:'There is news about your hospital visits. Open Vocura to see it.',hi:'आपकी अस्पताल की विज़िट में कुछ बदला है। देखने के लिए Vocura खोलें।'},
}
self.addEventListener('push', event => {
  // News for a patient carries which kind and which language, never whose visit it is.
  const [kind, lang] = (event.data?.text() ?? '').split(':')
  const text = VISIT[kind]
  event.waitUntil(self.registration.showNotification('Vocura', text
    ? {body:text[lang] ?? text.en,tag:kind,lang,icon:'/icon192.png'}
    : {body:'Open the staff desk to check for updates.',tag:'vocura-desk',icon:'/icon192.png'}))
})
self.addEventListener('notificationclick', event => {
  event.notification.close()
  const visit = event.notification.tag in VISIT
  event.waitUntil((async () => {
    for(const client of await self.clients.matchAll({type:'window'})){
      if(new URL(client.url).pathname===(visit?'/':'/staff')){
        client.postMessage({type:visit?'vocura-visit':'vocura-desk'})
        return client.focus()
      }
    }
    return self.clients.openWindow(visit?'/?account=1':'/staff#live')
  })())
})
