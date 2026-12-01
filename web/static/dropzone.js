// 이미지 끌어다 놓기(드래그 앤 드롭) 공통 동작. 캐릭터 소개 이미지 업로드(#dropzone)와 귀여운 소식 캐릭터 그림에서 같이 씁니다.
// - 끌어다 놓는 중에는 영역에 is-over 클래스를 붙여 표시합니다 (모양은 styles.css의 .dropzone).
// - 영역 안의 자식 요소 위를 지나갈 때 표시가 깜빡이지 않도록, 영역 밖으로 나갈 때만 표시를 지웁니다.
(() => {
  "use strict";

  const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp"];
  const isImage = (file) => IMAGE_TYPES.includes(file.type);

  function bind(zone, onFiles, { enabled = () => true } = {}) {
    const hasFiles = (e) => [...(e.dataTransfer ? e.dataTransfer.types : [])].includes("Files");
    for (const type of ["dragenter", "dragover"]) {
      zone.addEventListener(type, (e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        if (!enabled()) {
          e.dataTransfer.dropEffect = "none";
          return;
        }
        zone.classList.add("is-over");
      });
    }
    zone.addEventListener("dragleave", (e) => {
      if (!zone.contains(e.relatedTarget)) zone.classList.remove("is-over");
    });
    zone.addEventListener("drop", (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      zone.classList.remove("is-over");
      if (enabled()) onFiles([...e.dataTransfer.files]);
    });
  }

  window.SemogwiDropzone = { bind, isImage, IMAGE_TYPES };
})();
