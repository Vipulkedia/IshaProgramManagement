# Custom web app instead of no-code (AppSheet/Airtable) or Odoo

The core of this system is a scheduling *workflow* — teacher invitations with deadlines, ranked-shortlist cascades, WhatsApp/Telegram bot interaction, multi-touch reminders — not the database, which is small (10–20 programs/week in the pilot region). No-code platforms handle the database half well but cannot express the workflow half; we would have ended up maintaining a no-code app *plus* bolted-on custom code. We therefore build a single custom web application on deliberately boring, cheap, managed parts (managed Postgres free tier, ~$5/month app hosting, Gmail for email), maintained by one part-time technical volunteer with AI assistance.

## Considered options

- **Google AppSheet** — likely bundled free with the org's Workspace; excellent for CRUD/attendance views, but cannot do the WhatsApp bot or invitation cascade. Rejected to avoid a permanent two-half-systems split.
- **Odoo module** — org already runs Odoo, but not for program management, no organizational push to consolidate there, unknown hosting/admin situation, and Odoo customization is a rare skill among volunteers. Treated as scenery: no integration in v1; plain exports if finance ever needs data.
- **Airtable** — per-editor seat pricing blows the ₹3,000/month all-in budget cap.

## Consequences

- Bus-factor risk is real (one volunteer maintainer): mitigate with the most boring mainstream stack available, thorough docs, and no self-managed servers.
- Running cost ≈ ₹500–1,000/month, leaving headroom under the ₹3,000 cap for WhatsApp fees.
