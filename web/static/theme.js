// The Light or Dark theme picked in the site menu, applied before the page draws.
// Nothing stored: the page follows the device's setting.
try {
  const theme = localStorage.getItem("fc.theme");
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
} catch { /* storage blocked: follow the device */ }
// The free-account banner (Beat the Model, Fantasy points), hidden for 12 hours by its ×
try {
  if (Number(localStorage.getItem("fc.bannerHiddenUntil")) > Date.now()) document.documentElement.dataset.noBanner = "1";
} catch { /* storage blocked: the banner shows */ }
// The predicted XIs email box, put away for good by its ×
try {
  if (localStorage.getItem("fc.xiEmailHidden") === "1") document.documentElement.dataset.noXiEmail = "1";
} catch { /* storage blocked: the box shows */ }
