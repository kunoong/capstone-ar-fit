// 설치(홈 화면에 추가)를 위한 최소 서비스 워커. 아무것도 저장하지 않고 네트워크로 그대로 보낸다 —
// 판정·제품 목록이 늘 최신이어야 하고, 옛 화면이 남아 헷갈리는 일을 막으려고 캐시를 쓰지 않는다.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => e.respondWith(fetch(e.request)));
