// 인스타그램 연결 팝업의 마지막 화면 (/api/instagram/callback). 연 창에 결과를 알리고 닫습니다.
// Facebook을 거치면 브라우저가 opener 연결을 끊을 수 있어, 연 창은 /api/instagram/status도 함께 확인해야 합니다.
"use strict";

(() => {
  const box = document.getElementById("instagram-result");
  if (!box) return;
  const ok = box.dataset.result === "connected";
  const origin = box.dataset.origin || "";
  try {
    if (window.opener && origin) {
      window.opener.postMessage({ type: ok ? "instagram-connected" : "instagram-connect-failed", message: box.dataset.message || "" }, origin);
    }
  } catch (_) {
    // 연 창이 닫혔거나 연결이 끊긴 경우: 연 창은 status를 다시 확인합니다
  }
  if (ok) setTimeout(() => window.close(), 1500);
})();
