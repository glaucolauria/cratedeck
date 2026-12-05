---
name: frontend
description: Use when writing or changing cratedeck's React frontend (web/): a screen or component, a call to the gateway, rendering data from CrateDB, loading and error states, frontend dependencies, or the frontend's tests. React 19, Vite, TypeScript, pnpm, Vitest.
---

# Frontend

A single-page app in `web/`: React 19, TypeScript, built by Vite into the
gateway's static folder and served by the gateway. It talks to the
gateway's `/api` only (`gateway` skill), never to CrateDB.

## Layout

| File | Holds |
| --- | --- |
| `src/api.ts` | every call to the gateway, one function per endpoint, and `ApiError` |
| `src/App.tsx` | the screen; components next to it until a folder per screen is worth it |
| `src/*.test.tsx` | the tests, next to what they test |
| `src/index.css` | the styles; system fonts only |
| `vite.config.ts` | the build into `gateway/src/cratedeck_gateway/static`, the dev server and its `/api` proxy, Vitest |
| `eslint.config.js` | lint, including the bans below |

## Talking to the gateway

- Only through `api.ts`. A new endpoint is a new function there with its
  return type; a component never calls `fetch` itself.
- Paths are relative (`/api/...`): same origin, which the CSP requires.
  An id goes into a path through `encodeURIComponent`.
- Every failure becomes an `ApiError` whose `message` is safe to show: the
  gateway's own `message`, or a sentence `api.ts` writes. A component
  shows `error.message` and nothing from a raw exception.
- Every endpoint's function passes a type guard to `get()`: an answer of
  the wrong shape is an `ApiError`, not a crash that blanks the page.

## Rendering data

Every value from CrateDB is rendered as text (`SECURITY.md`, rule 2): JSX
text and attributes only.

- Banned, and ESLint fails on them: `dangerouslySetInnerHTML`, assigning
  `innerHTML` or `outerHTML`, `insertAdjacentHTML`, `eval`, `new Function`,
  `javascript:` URLs. semgrep's
  `p/react` checks the same.
- A value from the database never becomes an `href`, `src`, `action` or
  `style` without an allowlist: a `javascript:` URL is text that runs.
- The CSP allows this origin only: no inline `<script>` or `<style>` tag,
  no `style={...}` attribute (`style-src 'self'` blocks it: use a class),
  no font, image or script from elsewhere. A library that needs one does
  not fit.

## State

- A load is a `Load<T>`: `{ state: "loading" }`, `{ state: "error",
  message }` or `{ state: "ready", value }`. Every screen shows all three,
  plus the empty case in words: loading is a `role="status"`, an error a
  `role="alert"` that names what failed.
- `useEffect` loads, with a `current` flag set to `false` in its cleanup,
  so that a late answer never updates an unmounted component.
- A failure in one part does not blank the screen: one unreachable cluster
  is one row with its error, the others still show (`ClusterRow`).
- Local state until a need is shown. A state library, a router or a
  component kit is a dependency decision, made in an issue.

## Accessibility

Semantic HTML first: tables with `<caption>` and `scope`, headings in
order, labels on every input, `role="alert"` for an error (inside a
table cell, never on it: the cell keeps its role). The `ux` agent
reviews every change to a screen.

## Dependencies

pnpm, exact versions in `package.json`, `web/pnpm-lock.yaml`. A release
younger than seven days is not installed (`minimumReleaseAge` in
`pnpm-workspace.yaml`). A security fix younger than that gets an exact
`pkg@version` entry in `minimumReleaseAgeExclude`, and an override when a
dependency still asks for the vulnerable version; both say when they can
go. A new dependency needs a security note and a `cybersec` review.

## Tests

- Vitest and Testing Library, in jsdom. The network boundary is `fetch`:
  stub it with `vi.stubGlobal("fetch", ...)` answering per path, as
  `gateway()` in `App.test.tsx` does. No test reaches the gateway.
- Query by role and visible text, as a person finds things, not by class
  or test id.
- Each state has a test: loading turns ready (hold the answer with a
  promise the test resolves); empty; the gateway's error; the gateway not
  answering; an answer that is not JSON; an answer of the wrong shape.
- A screen that shows data from CrateDB has a test that a hostile value
  (`<img src=x onerror=...>`) appears as text and creates no element.

## Commands

```bash
make dev-gateway & make dev-web          # http://127.0.0.1:5173, reloads on save
make lint types test                     # the frontend's checks, with the gateway's
npm exec --yes --package=pnpm@<PNPM_VERSION> -- pnpm --dir web add -E <package>@<version>
```
