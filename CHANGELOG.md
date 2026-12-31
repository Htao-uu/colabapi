# Changes

## 0.2.3+zh.1

- Based on the original MIT-licensed colabapi 0.2.3.
- Default Simplified Chinese and selectable English, persistent locale, JSON language pack support.
- Modernized light theme, resource cards, session table, buttons and localized status labels.
- Localized account, instance lifecycle, monitoring and main CLI prompts without changing identifiers or remote commands.
- CJK wide-cell rendering / cursor alignment improvement in the embedded terminal; Unicode-safe redirected CLI output.
- Added offline localization/GUI-construction regression tests; retained upstream tests.
- Does not change Google authorization, force extra GPU use, or bypass Colab resource limits.

## 0.2.3+zh.2 — Studio

- Modern Tailwind CSS desktop/browser UI, native wrapper when available; classic Tk UI retained.
- Persistent light/dark theme; live resource cards with sparklines; session-selected actions and account menu.
- xterm.js real terminal with original local PTY and remote console transport; Lucide local icons.
- Explicit read-only demo mode and actual Chromium screenshots for Chinese/English in light/dark.
- Loopback-only local server, random token and origin checks, command whitelist.
- Added API and real browser regression tests. No actual GPU allocation or Google sign-in in tests.

## 0.2.3+zh.3 — Fixed desktop layout

- Fit all dashboard sections to the window; no page scrolling.
- Four cards stay in one row; compact layout for shorter windows.
- Paginate runtime list (two per page) and retain terminal scrollback without a visible scrollbar.
- Verified through real Chromium at 900×640, 1024×700, 1250×850 and 1440×900 and seven simulated sessions.
