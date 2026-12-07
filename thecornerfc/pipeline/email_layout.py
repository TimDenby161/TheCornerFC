"""The look shared by every email the jobs send to players (the round email, the results email): the
design drawn in Canva on 2026-12-07, as plain HTML that mail apps show the same way.

What keeps it out of spam folders, besides the domain's SPF, DKIM and DMARC (guide/accounts.md):
real text, never a picture of text, and no pictures at all (nothing to fetch, nothing hosted); a
plain-text copy beside it with the same words; one link per action, to thecornerfc.com only; tables
and inline styles, which is what mail apps read (the site's stylesheets and security policy don't
apply to an email). Every value put in is escaped here, so a display name can't add markup.
"""
from html import escape

INK = "#0d1410"
MUTED = "#5b655e"
PAPER = "#f4f5ef"
CARD = "#ffffff"
LINE = "#d8dbd0"
GREEN = "#1f7a4d"
LINK = "#1e589e"
FONT = "'Helvetica Neue', Helvetica, Arial, sans-serif"


def paragraph(text):
    return (f'<p style="margin:0 0 14px;font:16px/1.5 {FONT};color:{INK};">{escape(text)}</p>')


def note(text):
    return (f'<p style="margin:0 0 14px;font:14px/1.5 {FONT};color:{MUTED};">{escape(text)}</p>')


def bullets(items):
    """[(bold lead, rest)]: the round email's two games."""
    rows = "".join(
        f'<tr><td style="padding:0 0 10px;font:15px/1.5 {FONT};color:{INK};">'
        f'<strong style="color:{GREEN};">{escape(lead)}</strong> {escape(rest)}</td></tr>'
        for lead, rest in items)
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 6px;">{rows}</table>'


def scorecard(rows, verdict=None):
    """You against the model, one line a game: [(label, yours, the model's)], then a verdict line."""
    head = (f'<tr><td style="padding:8px 12px;font:12px {FONT};color:{MUTED};text-transform:uppercase;letter-spacing:.06em;"></td>'
            f'<td align="center" style="padding:8px 12px;font:bold 12px {FONT};color:{GREEN};text-transform:uppercase;letter-spacing:.06em;">You</td>'
            f'<td align="center" style="padding:8px 12px;font:bold 12px {FONT};color:{MUTED};text-transform:uppercase;letter-spacing:.06em;">The model</td></tr>')
    body = "".join(
        f'<tr><td style="padding:10px 12px;border-top:1px solid {LINE};font:15px {FONT};color:{INK};">{escape(label)}</td>'
        f'<td align="center" style="padding:10px 12px;border-top:1px solid {LINE};font:bold 20px {FONT};color:{INK};">{escape(str(yours))}</td>'
        f'<td align="center" style="padding:10px 12px;border-top:1px solid {LINE};font:20px {FONT};color:{MUTED};">{escape(str(model))}</td></tr>'
        for label, yours, model in rows)
    tail = (f'<tr><td colspan="3" style="padding:12px;border-top:1px solid {LINE};font:bold 15px {FONT};color:{GREEN};">{escape(verdict)}</td></tr>'
            if verdict else "")
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="margin:0 0 16px;border:1px solid {LINE};border-radius:8px;border-collapse:separate;">{head}{body}{tail}</table>')


def button(label, url):
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:8px 0 18px;"><tr>'
            f'<td style="border-radius:6px;background:{GREEN};">'
            f'<a href="{escape(url)}" style="display:inline-block;padding:13px 26px;font:bold 16px {FONT};'
            f'color:#ffffff;text-decoration:none;border-radius:6px;">{escape(label)}</a></td></tr></table>')


def code(text):
    """A one-time code, large and easy to copy (Supabase's reauthentication email)."""
    return (f'<p style="margin:4px 0 18px;padding:14px 18px;background:{PAPER};border:1px solid {LINE};border-radius:6px;'
            f'font:bold 28px/1.2 {FONT};letter-spacing:.2em;color:{INK};text-align:center;">{escape(text)}</p>')


def page(*, title, preheader, headline, blocks, footer, unsubscribe=None):
    """The whole email. blocks are pieces made above; footer is plain sentences; the last footer line
    holds the unsubscribe link (none for an account's own sign-up and reset emails)."""
    foot = "".join(f'<p style="margin:0 0 6px;font:12px/1.5 {FONT};color:{MUTED};">{escape(line)}</p>' for line in footer)
    stop = f'<a href="{escape(unsubscribe)}" style="color:{LINK};">Unsubscribe</a> · ' if unsubscribe else ""
    foot += (f'<p style="margin:0;font:12px/1.5 {FONT};color:{MUTED};">{stop}'
             f'TheCorner FC · <a href="https://thecornerfc.com" style="color:{LINK};">thecornerfc.com</a></p>')
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>{escape(title)}</title>
</head>
<body style="margin:0;padding:0;background:{PAPER};">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{escape(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER};">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;">
<tr><td style="background:{INK};border-radius:8px 8px 0 0;padding:16px 24px;font:bold 20px {FONT};color:#ffffff;letter-spacing:.01em;">TheCorner <span style="color:#5cc08c;">FC</span></td></tr>
<tr><td style="background:{GREEN};height:4px;line-height:4px;font-size:0;">&nbsp;</td></tr>
<tr><td style="background:{CARD};padding:28px 24px 12px;border:1px solid {LINE};border-top:0;border-radius:0 0 8px 8px;">
<h1 style="margin:0 0 18px;font:bold 24px/1.25 {FONT};color:{INK};">{escape(headline)}</h1>
{''.join(blocks)}
</td></tr>
<tr><td style="padding:18px 24px 0;">{foot}</td></tr>
</table>
</td></tr>
</table>
</body>
</html>
"""


# Supabase Auth's own emails, in the same design: pasted by the owner into Authentication -> Emails
# -> Templates on each project (Confirm signup, Reset password, Change email address, Magic link,
# Reauthentication) (site/email-templates/, kept equal to these by
# tests/test_email_layout.py). The links are the ones guide/accounts.md gives, so they work in any
# browser; {{ ... }} is Supabase's, filled in when it sends.
AUTH = {
    "confirm-signup": dict(
        subject="Confirm your TheCorner FC account",
        headline="Confirm your email",
        lines=["Thanks for signing up to TheCorner FC.",
               "Press the button to confirm this is your email address and finish creating your account."],
        button="Confirm my email",
        url="{{ .RedirectTo }}?token_hash={{ .TokenHash }}&type=email",
        footer="If you didn't sign up, you can ignore this email: no account is made until the link is used."),
    "reset-password": dict(
        subject="Reset your TheCorner FC password",
        headline="Reset your password",
        lines=["Someone asked to reset the password for your TheCorner FC account.",
               "Press the button to choose a new one. The link works once."],
        button="Choose a new password",
        url="{{ .RedirectTo }}?token_hash={{ .TokenHash }}&type=recovery",
        footer="If it wasn't you, ignore this email: your password stays as it is."),
    "change-email": dict(
        subject="Confirm your new email for TheCorner FC",
        headline="Confirm your new email",
        lines=["Someone asked to change the email address on your TheCorner FC account to this one.",
               "Press the button to confirm it. Until you do, the account keeps its old address."],
        button="Confirm my new email",
        url="{{ .RedirectTo }}?token_hash={{ .TokenHash }}&type=email_change",
        footer="If it wasn't you, ignore this email: nothing changes until the link is used."),
    "magic-link": dict(
        subject="Your TheCorner FC sign-in link",
        headline="Sign in to TheCorner FC",
        lines=["Here's the link you asked for to sign in to your TheCorner FC account.",
               "Press the button to sign in. The link works once and expires soon."],
        button="Sign me in",
        url="{{ .RedirectTo }}?token_hash={{ .TokenHash }}&type=magiclink",
        footer="If it wasn't you, ignore this email: nobody can sign in without the link."),
    "reauthentication": dict(
        subject="Your TheCorner FC confirmation code",
        headline="Confirm it's you",
        lines=["Enter this code on TheCorner FC to confirm it's you. It works once and expires soon."],
        code="{{ .Token }}",
        footer="If it wasn't you, ignore this email and nothing will change."),
}


def auth_template(name):
    t = AUTH[name]
    action = code(t["code"]) if "code" in t else button(t["button"], t["url"])
    return page(title=t["subject"], preheader=t["lines"][0], headline=t["headline"],
                blocks=[*(paragraph(line) for line in t["lines"]), action],
                footer=[t["footer"]])
