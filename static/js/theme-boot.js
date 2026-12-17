/* Apply the saved palette before the stylesheet to avoid a first-paint flash. */
(function () {
  var theme = "light";
  try {
    var saved = localStorage.getItem("satisar-theme") || localStorage.getItem("theme") || localStorage.getItem("satisar_theme");
    theme = saved === "dark" || saved === "light"
      ? saved
      : (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  } catch (error) {}
  document.documentElement.dataset.theme = theme;
  document.documentElement.classList.toggle("light-theme", theme === "light");
  document.documentElement.classList.toggle("dark-theme", theme === "dark");
})();
