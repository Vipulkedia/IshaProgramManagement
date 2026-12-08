"""The settings the server must have before it may start.

On a laptop (DEBUG on) every setting has a harmless default, so the app runs with no
setup. On the server those defaults are dangerous: a secret key anybody can read in the
code lets them forge a login, and links built from 127.0.0.1 point at the reader's own
computer. So with DEBUG off, settings.py asks this module what is wrong and refuses to
start until it is fixed. Plain Python, no Django, because it runs while settings load.
"""

# The key a laptop uses when .env sets none. Public: it is in the code.
LAPTOP_SECRET_KEY = "dev-only-key-change-before-deploying"

# Django's own server check wants at least this many characters, this many different.
SHORTEST_SECRET_KEY = 50
FEWEST_DIFFERENT_CHARACTERS = 5

LAPTOP_HOSTS = {"localhost", "127.0.0.1", "[::1]"}
PLACEHOLDER_EMAIL_DOMAINS = ("@example.org", "@example.com")


def server_problems(*, secret_key, allowed_hosts, from_email, site_base_url, email_host):
    """What is missing or still a laptop value, one plain sentence each. Empty if nothing."""
    problems = []
    if (
        not secret_key
        or secret_key == LAPTOP_SECRET_KEY
        or len(secret_key) < SHORTEST_SECRET_KEY
        or len(set(secret_key)) < FEWEST_DIFFERENT_CHARACTERS
    ):
        problems.append(
            f"SECRET_KEY is missing, too short (under {SHORTEST_SECRET_KEY} characters), too "
            "plain, or the laptop's. Make a new one with: "
            'python -c "import secrets; print(secrets.token_urlsafe(50))"'
        )
    if not [host for host in allowed_hosts if host not in LAPTOP_HOSTS]:
        problems.append("ALLOWED_HOSTS names only the laptop. Add the server's web address, without https://.")
    if not from_email or from_email.lower().endswith(PLACEHOLDER_EMAIL_DOMAINS):
        problems.append("DEFAULT_FROM_EMAIL is missing or a placeholder. Set the address emails come from.")
    address = site_base_url.lower()
    if not address.startswith("https://") or any(host in address for host in LAPTOP_HOSTS):
        problems.append(
            "SITE_BASE_URL is missing, on the laptop, or not https. Every link in every email "
            "is built from it. Set the server's real https address."
        )
    if not email_host:
        problems.append("EMAIL_HOST is missing, so emails would only be printed to the log. Set the mail server.")
    return problems
