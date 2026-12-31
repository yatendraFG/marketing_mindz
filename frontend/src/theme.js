// Light or dark. Saved in this browser only, because it belongs to the screen.
const KEY = 'theme'

export const THEMES = {
  auto: 'Same as this device',
  light: 'Light',
  dark: 'Dark',
}

export function savedTheme() {
  try {
    const theme = localStorage.getItem(KEY)
    return theme in THEMES ? theme : 'auto'
  } catch {
    return 'auto' // the browser does not allow saving
  }
}

export function showTheme(theme) {
  document.documentElement.dataset.theme = theme
  try {
    localStorage.setItem(KEY, theme)
  } catch {
    // It still works until the page is closed.
  }
}
