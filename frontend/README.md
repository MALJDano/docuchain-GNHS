# React + Vite

## Public Homepage and Admin Routes

- `/` is the public Docuchain homepage.
- Staff routes live under `/admin`; `/admin` opens `/admin/home`, and staff sign-in is `/admin/login`.
- Requestor routes remain under `/requestor`.
- Active users with the `Admin` role can open **Landing Page** in the admin navigation at `/admin/landing-page`.

The editor manages the page title, headline, introduction, logo and cover image URLs, image description, two CTA labels and links, one to six information sections, and footer text. **Save and publish** publishes immediately. Empty image URLs use the bundled school logo and campus photograph. Custom assets must already be hosted at an HTTP(S) URL or site-relative path; this editor does not upload files. CTA links accept HTTP(S) URLs and site-relative paths.

`GET /api/landing` is public. `PUT /api/landing` uses the existing JWT authentication and verifies that the account is an active administrator in the database. Content is stored in the existing MongoDB database, in the `site_content` collection with `_id: "landing"`. No migration or seed is needed: the API returns default school content until the first save. Public content is refetched when the page opens or regains focus.

Start the backend and frontend using the existing environment configuration. When changing frontend ports, add the new origin to the backend's CORS allowlist. Backend regression checks: run `.venv/bin/python -m unittest test_landing test_auth_login -v` from the backend directory. Frontend build: `npm run build`.

This template provides a minimal setup to get React working in Vite with HMR and some ESLint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the ESLint configuration

If you are developing a production application, we recommend using TypeScript with type-aware lint rules enabled. Check out the [TS template](https://github.com/vitejs/vite/tree/main/packages/create-vite/template-react-ts) for information on how to integrate TypeScript and [`typescript-eslint`](https://typescript-eslint.io) in your project.
