"""The welcome email a newsletter subscriber receives.

Built the way email clients need it: a 600px table layout with inline styles (Gmail,
Outlook and Apple Mail ignore most <style> rules), a hidden preheader, a "bulletproof"
button, images with alt text (many clients block images until asked), and a plain-text
twin. Colours are the site's light theme. Images live in frontend/public/email/.
"""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from urllib.parse import urlparse

from app.config import get_settings
from app.services.credits import free_monthly_credits
from app.services.newsletter import unsubscribe_page_url

# The site's light theme (frontend/src/index.css)
PAGE_BG = "#f4eee5"
CARD_BG = "#ffffff"
INK = "#302a24"
INK_SOFT = "#655b51"
INK_MUTE = "#82776c"
LINE = "#e9dfd3"
ACCENT = "#c2410c"
ACCENT_DARK = "#a63a10"
ACCENT_SOFT = "#fbe9dd"
OK, OK_SOFT = "#1f6f5c", "#e4f2ed"
WARN, WARN_SOFT = "#b26a0c", "#fbf0dc"
BAD, BAD_SOFT = "#c7364f", "#fbe9ec"
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"

# What subscribers get, in the order shown
PERKS = (
    ("Deliverability playbooks", "Practical ways to cut bounces, dodge spam traps and keep your sender reputation healthy."),
    ("Product updates", "New checks, faster bulk verification and features the moment they ship."),
    ("Behind the scenes", "What we're building next and why, so you can plan your email work around it."),
)
# The sample report: what a checked list looks like
SAMPLE = (
    ("ana@example.com", "Valid", "Mailbox exists", OK, OK_SOFT),
    ("team@example.org", "Risky", "Role address", WARN, WARN_SOFT),
    ("bob@exmaple.com", "Invalid", "Domain typo", BAD, BAD_SOFT),
)


def _perk_rows() -> str:
    rows = []
    for number, (title, body) in enumerate(PERKS, start=1):
        rows.append(
            f"""<tr><td style="padding:0 0 18px 0;">
  <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%"><tr>
    <td width="44" valign="top" style="padding-top:2px;">
      <div style="width:32px;height:32px;border-radius:16px;background:{ACCENT_SOFT};color:{ACCENT_DARK};font:700 14px/32px {FONT};text-align:center;">{number}</div>
    </td>
    <td valign="top" style="font-family:{FONT};">
      <div style="font-size:16px;line-height:22px;font-weight:700;color:{INK};">{escape(title)}</div>
      <div style="font-size:14px;line-height:21px;color:{INK_SOFT};padding-top:2px;">{escape(body)}</div>
    </td>
  </tr></table>
</td></tr>"""
        )
    return "\n".join(rows)


def _sample_rows() -> str:
    rows = []
    for i, (address, verdict, reason, colour, soft) in enumerate(SAMPLE):
        border = f"border-top:1px solid {LINE};" if i else ""
        rows.append(
            f"""<tr>
  <td style="{border}padding:12px 16px;">
    <div style="font:500 14px/20px {MONO};color:{INK};word-break:break-all;">{escape(address)}</div>
    <div style="font:12px/17px {FONT};color:{INK_MUTE};padding-top:2px;">{escape(reason)}</div>
  </td>
  <td align="right" valign="middle" style="{border}padding:12px 16px;white-space:nowrap;">
    <span style="display:inline-block;padding:3px 10px;border-radius:999px;background:{soft};color:{colour};font:700 12px/16px {FONT};">{escape(verdict)}</span>
  </td>
</tr>"""
        )
    return "\n".join(rows)


def welcome_email(to: str) -> tuple[str, str, str]:
    """(subject, plain text, HTML) for a new newsletter subscriber."""
    s = get_settings()
    name = s.app_name
    app_url = s.public_app_url
    site = urlparse(app_url).netloc or app_url
    credits = f"{free_monthly_credits():,}"
    unsubscribe = unsubscribe_page_url(to)
    year = datetime.now(timezone.utc).year

    subject = f"Welcome to {name}: you're on the list"
    preheader = f"Deliverability tips, product news, and {credits} free verification credits every month."

    text = f"""Welcome aboard. You're on the list.

Thanks for subscribing to {name}. Every few weeks we'll send one short, useful email. No fluff, and we never share your address.

What you'll get
{chr(10).join(f"{i}. {title}: {body}" for i, (title, body) in enumerate(PERKS, start=1))}

A taste of what {name} does
{chr(10).join(f"- {address}: {verdict} ({reason.lower()})" for address, verdict, reason, _, _ in SAMPLE)}

Try it free: every account gets {credits} verification credits a month, no card needed.
Start verifying: {app_url}/register
See plans and pricing: {app_url}/pricing

You're receiving this because {to} subscribed at {site}.
Unsubscribe: {unsubscribe}
(c) {year} {name}
"""

    html = f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/xhtml">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="x-apple-disable-message-reformatting">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>{escape(subject)}</title>
<style>
  /* Phones: less side padding. Clients without <style> support keep the desktop spacing. */
  @media (max-width: 520px) {{
    .px {{ padding-left: 20px !important; padding-right: 20px !important; }}
    .h1 {{ font-size: 26px !important; line-height: 32px !important; }}
  }}
</style>
</head>
<body style="margin:0;padding:0;background:{PAGE_BG};-webkit-text-size-adjust:100%;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">{escape(preheader)}&#8199;&#65279;&#847;&#8199;&#65279;&#847;&#8199;&#65279;&#847;</div>
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background:{PAGE_BG};">
<tr><td align="center" style="padding:32px 12px;">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="600" style="width:100%;max-width:600px;">

  <!-- Brand bar -->
  <tr><td style="padding:0 8px 20px 8px;">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%"><tr>
      <td valign="middle">
        <a href="{escape(app_url)}" style="text-decoration:none;">
          <img src="{escape(app_url)}/email/logo.png" width="36" height="36" alt="" style="display:inline-block;vertical-align:middle;border:0;border-radius:9px;">
          <span style="display:inline-block;vertical-align:middle;padding-left:10px;font:700 19px/36px {FONT};color:{INK};letter-spacing:-0.2px;">{escape(name)}</span>
        </a>
      </td>
      <td align="right" valign="middle" style="font:700 11px/16px {FONT};letter-spacing:2px;text-transform:uppercase;color:{INK_MUTE};">Newsletter</td>
    </tr></table>
  </td></tr>

  <!-- Card -->
  <tr><td style="background:{CARD_BG};border:1px solid {LINE};border-radius:18px;overflow:hidden;">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%">

      <tr><td style="height:6px;line-height:6px;font-size:0;background:{ACCENT};border-radius:18px 18px 0 0;">&nbsp;</td></tr>

      <!-- Hero -->
      <tr><td class="px" align="center" style="padding:28px 40px 0 40px;">
        <img src="{escape(app_url)}/email/welcome-hero.jpg" width="440" alt="A friendly doorman letting good emails in and turning a broken one away" style="display:block;width:100%;max-width:440px;height:auto;border:0;font:14px/20px {FONT};color:{INK_MUTE};">
      </td></tr>
      <tr><td class="px" align="center" style="padding:24px 40px 0 40px;font-family:{FONT};">
        <div style="font-size:12px;line-height:16px;font-weight:700;letter-spacing:2.4px;text-transform:uppercase;color:{ACCENT};">Welcome aboard</div>
        <h1 class="h1" style="margin:10px 0 0 0;font-size:30px;line-height:36px;font-weight:800;color:{INK};letter-spacing:-0.5px;">You&rsquo;re on the list.</h1>
        <p style="margin:14px 0 0 0;font-size:16px;line-height:25px;color:{INK_SOFT};">
          Thanks for subscribing to {escape(name)}. Every few weeks we&rsquo;ll send one short, useful email.
          No fluff, and we never share your address.
        </p>
      </td></tr>

      <!-- Perks -->
      <tr><td class="px" style="padding:32px 40px 0 40px;">
        <div style="border-top:1px solid {LINE};padding-top:28px;font:700 12px/16px {FONT};letter-spacing:2px;text-transform:uppercase;color:{INK_MUTE};">What you&rsquo;ll get</div>
      </td></tr>
      <tr><td class="px" style="padding:18px 40px 0 40px;">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%">
{_perk_rows()}
        </table>
      </td></tr>

      <!-- Sample report -->
      <tr><td class="px" style="padding:10px 40px 0 40px;">
        <div style="font:700 12px/16px {FONT};letter-spacing:2px;text-transform:uppercase;color:{INK_MUTE};padding-bottom:12px;">A taste of what {escape(name)} does</div>
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="border:1px solid {LINE};border-radius:12px;border-collapse:separate;background:#fffdfa;">
{_sample_rows()}
        </table>
      </td></tr>

      <!-- Offer + button -->
      <tr><td class="px" style="padding:28px 40px 36px 40px;">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background:{ACCENT_SOFT};border-radius:14px;">
          <tr><td align="center" style="padding:28px 24px;font-family:{FONT};">
            <div style="font-size:20px;line-height:27px;font-weight:800;color:{INK};">Try it free: {credits} credits every month</div>
            <div style="font-size:14px;line-height:21px;color:{INK_SOFT};padding-top:6px;">Every account gets {credits} verification credits a month. No card needed.</div>
            <table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:20px auto 0 auto;"><tr>
              <td align="center" bgcolor="{ACCENT}" style="border-radius:999px;">
                <a href="{escape(app_url)}/register" style="display:inline-block;padding:14px 30px;font:700 15px/20px {FONT};color:#ffffff;text-decoration:none;border-radius:999px;">Start verifying free &rarr;</a>
              </td>
            </tr></table>
            <div style="padding-top:14px;font-size:13px;line-height:18px;">
              <a href="{escape(app_url)}/pricing" style="color:{ACCENT_DARK};font-weight:600;text-decoration:underline;">See plans &amp; pricing</a>
            </div>
          </td></tr>
        </table>
      </td></tr>

    </table>
  </td></tr>

  <!-- Footer -->
  <tr><td align="center" style="padding:24px 24px 0 24px;font-family:{FONT};font-size:12px;line-height:19px;color:{INK_MUTE};">
    You&rsquo;re receiving this because <span style="color:{INK_SOFT};">{escape(to)}</span> subscribed at
    <a href="{escape(app_url)}" style="color:{INK_SOFT};text-decoration:underline;">{escape(site)}</a>.<br>
    <a href="{escape(unsubscribe)}" style="color:{INK_SOFT};text-decoration:underline;">Unsubscribe</a>
    &nbsp;&middot;&nbsp;
    <a href="{escape(app_url)}" style="color:{INK_SOFT};text-decoration:underline;">Visit website</a>
    <div style="padding-top:12px;">&copy; {year} {escape(name)}. Built for cleaner lists and better inboxes.</div>
  </td></tr>

</table>
</td></tr>
</table>
</body>
</html>
"""
    return subject, text, html
