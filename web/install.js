// 홈 화면에 추가 안내 (PWA). 이미 앱으로 열었으면 아무것도 안 보인다.
// 아이폰 Safari 는 설치 창이 없어서 "공유 → 홈 화면에 추가"를 글로 알려 주고,
// 안드로이드 크롬은 beforeinstallprompt 가 오면 "앱으로 설치" 버튼을 보인다. 닫으면 이 기기에서는 다시 안 보인다.
(function () {
  var ua0 = navigator.userAgent;
  var iOS0 = /iPhone|iPad|iPod/.test(ua0) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  // 서비스 워커는 안드로이드 설치 조건 때문에만 쓴다. 아이폰은 필요 없고, AR 파일(/ar.usdz) 요청을 가로채
  // AR Quick Look 이 안 열릴 위험이 있어 등록하지 않는다
  if (!iOS0 && "serviceWorker" in navigator) navigator.serviceWorker.register("sw.js", { scope: "./" }).catch(function () {});
  var KEY = "jaebom-install-hint-closed";
  var hint = document.getElementById("install-hint");
  if (!hint) return;
  var standalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
  if (standalone) return;
  try { if (localStorage.getItem(KEY)) return; } catch (e) { /* 저장 못 하는 브라우저면 매번 보인다 */ }

  var text = document.getElementById("install-text");
  var go = document.getElementById("install-go");
  var ua = navigator.userAgent;
  var iOS = /iPhone|iPad|iPod/.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  var touch = navigator.maxTouchPoints > 0;

  function close() {
    hint.hidden = true;
    try { localStorage.setItem(KEY, "1"); } catch (e) { /* 무시 */ }
  }
  document.getElementById("install-close").addEventListener("click", close);

  if (iOS) {
    // 아이폰·아이패드: Safari 의 공유 버튼에서만 추가할 수 있다 (다른 브라우저 앱 안이면 Safari 로 열라고)
    var safari = /Safari/.test(ua) && !/CriOS|FxiOS|EdgiOS|KAKAOTALK|NAVER|Instagram|FBAN/.test(ua);
    text.innerHTML = safari
      ? "<b>홈 화면에 재봄을 추가하면</b> 앱처럼 열려요. 아래 <b>공유</b> 버튼 → <b>홈 화면에 추가</b>"
      : "<b>Safari 로 열면</b> 홈 화면에 앱처럼 추가할 수 있어요";
    hint.hidden = false;
    return;
  }
  if (!touch) return;   // 컴퓨터에서는 안내하지 않는다
  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();
    var prompt = e;
    text.innerHTML = "<b>재봄을 앱으로 설치하면</b> 홈 화면에서 바로 열려요";
    go.hidden = false;
    hint.hidden = false;
    go.addEventListener("click", function () {
      prompt.prompt();
      prompt.userChoice.then(function () { close(); });
    }, { once: true });
  });
  window.addEventListener("appinstalled", close);
})();
