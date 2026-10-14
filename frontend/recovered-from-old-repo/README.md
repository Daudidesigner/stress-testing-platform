# Recovered from the old frontend repository

These six files were tracked by `frontend/.git` (a stale Vite-template repo
with a single "Initial commit") but had been deleted from the working tree, so
that repo held the only copy. They were extracted before the nested repository
was removed and the frontend came under the project's own repo.

They are **not wired into the app** — nothing imports them, and they are kept
only so the deletion is reversible.

| File | What it was |
|---|---|
| `src/pages/OfficialTableA1.jsx` | A page for `/api/data/table-a1-official`, an endpoint that now 500s because its table was never created. The Data tab replaced it. |
| `public/favicon.svg`, `public/icons.svg` | Replaced by `public/favicon.png`. |
| `src/assets/hero.png`, `react.svg`, `vite.svg` | Vite template boilerplate. |

Delete this folder once you are satisfied nothing here is needed.
