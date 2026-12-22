export type ThemePref = "light" | "dark" | "system";

export function applyTheme(pref: ThemePref) {
  const dark = pref === "dark" || (pref === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

export function getTheme(): ThemePref {
  return (localStorage.getItem("backroom.theme") as ThemePref) || "system";
}

export function setTheme(pref: ThemePref) {
  localStorage.setItem("backroom.theme", pref);
  applyTheme(pref);
}
