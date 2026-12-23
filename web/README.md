# Chess Analytics web app

The Next.js frontend (ADR-043); it replaced the Streamlit dashboard (ADR-048).
The browser talks only to this app; its server calls the FastAPI backend with the
session token, kept in an HttpOnly cookie.

```bash
npm install
npm run dev          # http://localhost:3000, API at CHESS_API_URL (default localhost:8000)
# `dev` and `build` first copy the in-browser Stockfish to public/engine/ (ADR-050)
npm test             # unit tests (Vitest)
npm run lint && npm run typecheck
npm run gen:api      # regenerate src/lib/api-schema.d.ts after changing the API
```

Set `CHESS_COOKIE_SECURE=false` when running a production build over plain http.
