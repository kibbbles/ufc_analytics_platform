# Color scheme

Every color on the site comes from a token in the `@theme` block of `frontend/src/index.css`.
Components never hardcode a hex value.
This file says what each color means, so the same color never carries two meanings.

Most tokens come in pairs.
The unsuffixed token is the dark-mode value and the `-light` token is the light-mode value, for example `text-[var(--color-error-light)] dark:text-[var(--color-error)]`.

## Meanings

| Meaning | Token | Light | Dark | Where |
|---|---|---|---|---|
| Brand, navigation, primary actions | `--color-primary` | `#e63946` | `#e63946` | Active nav tab, buttons, focus rings, the "Next" event badge, the model's bar in the baselines chart |
| Live: happening right now | `--color-accent` | `#0e7490` | `#4cc9f0` | "In progress" badge, "Now" on the Now strip, a section's "Under way", the outline after jumping to a bout |
| Wrong pick, loss, money lost | `--color-error` | `#dc2626` | `#f87171` | The ✗ on scorecard rows, "Avg conviction · wrong", L badges, losses on the betting page |
| Correct pick, win, money won | `--color-success` | `#16a34a` | `#4ade80` | The ✓ on scorecard rows, W badges, profit |
| Upset, pending, caution | `--color-warning` | `#d97706` | `#fbbf24` | The ~ on upsets, "Result pending", Title badges in a fighter's fight history |
| Neutral | `--color-text-*`, `--color-surface-*` | | | "Final", "Cancelled", "Up next", everything else |

## Rules

Red means one of two things, and the shade tells them apart.
Brand red (`--color-primary`) marks where you are and what you can press.
Error red (`--color-error`) marks a wrong pick or a loss.
Neither is used for anything live.

Live is cyan.
A friend pointed out during UFC 335 (Dec 12, 2026) that a red "In progress" badge next to a red ✗ read as the same thing.
Since then, anything that describes the present moment uses `--color-accent`, and a red mark on a fight card always means a result.

Live never depends on color alone.
The `live` variant of `Badge` draws a dot before its text, so the state reads without telling cyan from red.
Use `<Badge variant="live">` for a live badge and `LIVE_TEXT` in `LiveCard.tsx` for live text.
Do not use `variant="primary"` for live state.

Cyan has one other meaning, and both are always labeled.
The Vegas line on a fight card's probability bar is also cyan, with the word "Vegas" beside it.
During an event a card can show both the "In progress" badge and the Vegas tick; the badge's dot and the labels keep them apart.
Info toasts, info tooltips and the range sliders also use cyan, and none of those appear on a live card.

KO/TKO uses the first chart color (`--color-chart-1`, the same hex as brand red) in method labels and charts.
That is a categorical series color, not an error, and it sits beside the submission and decision colors.

## Contrast

Light-mode tokens are chosen for contrast on white.
Cyan `#0e7490` is 5.4:1 on white, where the dark-mode `#4cc9f0` would be 1.9:1, so live text in light mode must use `--color-accent-light`.
Muted text `#5b6b82` is 5.2:1 on light cards and 5.3:1 on dark cards.
