(() => {
  "use strict";

  /* Best-effort front-end guard: hide the browser context menu and common
     view-source / devtools shortcuts. This raises the bar for casual copying;
     no web page can completely prevent a user who controls the browser. */
  const blocked = (event) => {
    const key = String(event.key || "").toLowerCase();
    const code = String(event.code || "");
    if (key === "f12" || code === "f12") return true;
    if ((event.ctrlKey || event.metaKey) && event.shiftKey && ["i", "j", "c", "k"].includes(key)) return true;
    if (event.metaKey && event.altKey && ["i", "j", "c", "u"].includes(key)) return true;
    if ((event.ctrlKey || event.metaKey) && !event.shiftKey && ["u", "s"].includes(key)) return true;
    return false;
  };

  const stop = (event) => {
    event.preventDefault();
    event.stopPropagation();
    return false;
  };

  document.addEventListener("contextmenu", stop, true);
  document.addEventListener("keydown", (event) => {
    if (blocked(event)) stop(event);
  }, true);
})();