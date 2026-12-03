# NewAPIs site settings

`options.json` is the public, non-secret settings snapshot applied through the administrator options API. It covers the old site's operations, dashboard, system and other settings with names and routes adapted for the new upstream version. It does not import users, balances, model channels, model prices, payment credentials or compliance attestations.

The HTML and Markdown files are editable content sources. Replace `{{LOGO_DATA_URI}}` in HTML with `data:image/webp;base64,` followed by the Base64 encoding of `logo.webp` before updating the corresponding option. The logo is the user-supplied original WebP, without resizing or editing. `options.json` already includes the encoded logo and rendered content.

Apply options through `PUT /api/option/` with an authenticated root administrator; do not modify the database directly. Keep SMTP credentials and any private option backups outside this public repository. Normal releases preserve the database and do not overwrite later administrator edits with this snapshot.

Use `https://www.newapi.si` for all website navigation links and `ServerAddress`. Keep `newapi.si` for plain-text branding, and `https://api.newapi.si/v1` for API access. Passkey RP IDs and allowed origins are authentication settings, not navigation links, and continue to support the existing site domains.

The old setting `console_setting.faq_enable` is mapped to `console_setting.faq_enabled`. Navigation uses the current `/dashboard/overview`, `/keys`, `/usage-logs`, `/security` and `/pricing` routes. The documentation link points to the working `/about` guide. Passkey domains are configured separately using `/api/option/passkey/domains`, with `newapi.si` as RP ID and the three HTTPS site origins.

Invitation rewards remain zero because the new version requires the root administrator's own payment compliance confirmation before enabling nonzero rewards. Old model availability, uptime, free-credit, support-contact and payment promises have been rewritten for the current empty station. No automatic confirmation of these terms is performed.
