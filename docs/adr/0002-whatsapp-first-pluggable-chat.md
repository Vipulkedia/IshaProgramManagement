# WhatsApp first, Telegram fallback, chat channel pluggable

Teachers and volunteers already coordinate on WhatsApp, so invitations, reminders, and the `/schedule` bot go there — meeting people where they are beats a free channel nobody opens. WhatsApp's Business (Cloud) API requires Meta approval and charges per utility message (~₹0.12 in India; our ~1–2k messages/month ≈ ₹200–400), which fits the budget. Email remains the guaranteed baseline channel for everyone regardless of chat adoption.

If WhatsApp approval or costs prove painful, we switch to Telegram (free, best-in-class bot support). To keep that switch cheap, all chat sending/receiving goes through one internal notification interface — no WhatsApp specifics may leak into the workflow logic.
