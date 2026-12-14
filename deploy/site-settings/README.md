# IAPI site settings

`options.json` is the public, non-secret settings snapshot applied through the administrator options API. It covers the old site's operations, dashboard, system and other settings with names and routes adapted for the new upstream version. It does not import users, balances, model channels, model prices, payment credentials or compliance attestations.

The HTML and Markdown files are editable content sources. Replace `{{LOGO_DATA_URI}}` in HTML with `data:image/webp;base64,` followed by the Base64 encoding of `logo.webp` before updating the corresponding option. The logo is the user-supplied original WebP, without resizing or editing. `options.json` already includes the encoded logo and rendered content.

Apply options through `PUT /api/option/` with an authenticated root administrator; do not modify the database directly. Keep SMTP credentials and any private option backups outside this public repository. Normal releases preserve the database and do not overwrite later administrator edits with this snapshot.

Transactional mail uses the verified Resend domain `newapi.si` and the sender `IAPI <no-reply@newapi.si>`. The live SMTP configuration follows [Resend's SMTP settings](https://resend.com/docs/send-with-smtp): `smtp.resend.com:465` with TLS certificate verification, username `resend`, and a sending-only API key stored in the application's private settings. Domain verification and server-side SMTP authentication have been checked; this setup check does not send an email.

Use `https://iapi.si` for website navigation and `ServerAddress`. Use `https://api.iapi.si` for `TaskPublicAddress` and `https://api.iapi.si/v1` for API clients. Keep redirect aliases out of the session trust list.

The old setting `console_setting.faq_enable` is mapped to `console_setting.faq_enabled`. Navigation uses the current `/dashboard/overview`, `/keys`, `/usage-logs`, `/security` and `/pricing` routes. Documentation links point to `https://docs.iapi.si`, published from [newapi-si-docs](https://github.com/btcfoxman/newapi-si-docs) by its independent `build_docs_si.py` pipeline. Passkey domains are configured separately using `/api/option/passkey/domains`, with `iapi.si` as RP ID and `https://iapi.si` and `https://api.iapi.si` as origins.

The homepage follows the existing new-api site's visual structure: branded hero, feature cards, model-to-API diagram, integration example, console preview, and registration call to action. It supports narrow screens and the application's dark theme. The site-source footer link is removed; upstream QuantumNous/new-api attribution is retained. Changes to this HTML and the public options snapshot are content updates through the administrator API and require no application build or production restart.

To rebuild and publish documentation from this application's checkout, run `python tools/newapi_docs_build/build_docs_si.py --push` with GitHub CLI authenticated. It dispatches the independent documentation workflow; without `--push`, the result is a validated download artifact. The generator and source pages live in `btcfoxman/newapi-si-docs` and do not modify the existing `new-api-docs` project.

Set `DEFAULT_LANGUAGE=en` in the private backend environment. First visits use English. Saved language choices take precedence. The frontend translates the English text listed in `web/src/i18n/site-copy.json` using the seven interface locales. When editing public copy, update that list and the locale files together. New administrator text stays in its original language until translated. Documentation uses English first and localized links for the other six languages.

Invitation rewards default to zero. Only the site owner can confirm payment compliance. The public snapshot omits private payment settings and does not confirm any terms. Follow the [USDT checkout instructions](../README.md#usdt-checkout) before activating payment methods.
