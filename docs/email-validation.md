# How Vali-Mail decides whether an email address is valid

This document follows one email address from the moment someone presses **Verify** to the moment a result comes back. It covers:

- every check the system runs
- every outside system it contacts
- every rule that turns those checks into a verdict

Each section names the file where the logic lives, so you can open the code next to it.

---

## 1. The short version

Every address ends with one of four **statuses**:

| Status | Meaning | What to do |
|---|---|---|
| **Valid** | The address can receive mail. | Safe to send |
| **Risky** | The address probably exists, but something about it is a concern: a throwaway domain, a shared inbox like `info@`, a domain that accepts everything, or a likely typo. | Send with caution |
| **Invalid** | The address cannot receive mail: bad format, the domain does not exist, the domain takes no mail, or the mail server said the mailbox does not exist. | Do not send |
| **Unknown** | The system could not get a clear answer: DNS timed out, the mail server answered vaguely, or the check failed on our side (our IP was refused, port 25 blocked, timeout, bulk time limit). The user gets their credit back. | Try again later |

To get there, the system runs these checks **in this order**, and stops early when an earlier one already decides the answer:

1. **Syntax**: is it written like an email address?
2. **Domain and MX (DNS)**: does the domain exist, and does it name a mail server?
3. **Disposable**: is it a throwaway inbox service?
4. **Role and do-not-mail**: is it `info@`, `support@`, `noreply@`, `abuse@`…?
5. **Mailbox probe (SMTP)**: does that domain's mail server accept this exact mailbox?
6. **Catch-all**: does the server accept *any* address, even a made-up one?
7. **Extras**: typo suggestion, free provider, mail provider name, domain age, first and last name.

Then a **scoring step** turns all of that into a status, a score from 0 to 100, a confidence level and a send recommendation.

The four statuses and the steps above are most of what you need. The rest of this document is the detail.

---

## 2. Where the request goes (the full "hit" path)

### 2.1 Single address (the Verify page)

```
Browser (Verify page)
  │  POST /api/v1/verify   { "email": "..." }   + sign-in token or API key
  ▼
Rate limiter ─────────────── more than 120 requests/minute from one IP → 429
  ▼
Who is this?  ───────────── sign-in token (JWT) or API key (X-API-Key) → else 401
  ▼
May they use it? ────────── "verify" service granted + email address confirmed → else 403
  ▼
Charge 1 credit ─────────── no credits → 402 (refunded automatically if anything below fails)
  ▼
validate_email_address() ── runs the checks in section 3 (DNS, mail server, …)
  ▼
User's allow / block list ─ can override the result (section 6)
  ▼
Save to database ────────── email encrypted at rest (section 9)
  ▼
Status "unknown"? ───────── refund the credit
  ▼
JSON response → the page shows the status, score, reasons and each check
```

| Step | Code |
|---|---|
| Browser call | `frontend/src/api/client.ts` → `verifyEmail()` |
| Endpoint | `backend/app/api/verify.py` → `verify_email()` |
| Rate limit | `backend/app/middleware.py` → `RateLimitMiddleware` |
| Sign-in / API key | `backend/app/deps.py` → `get_current_user()` |
| Service grant + confirmed email | `backend/app/deps.py` → `require_service()`; `services/service_access.py`, `services/email_verification.py` |
| Charge / refund | `backend/app/services/credits.py` → `charged()`, `refund_unknown()` |
| The checks | `backend/app/services/validator.py` → `validate_email_address()` |
| Allow / block list | `backend/app/services/address_rules.py` |
| Save | `backend/app/services/persistence.py` |
| Response shape | `backend/app/api/responses.py` → `verify_response()` |

### 2.2 Several addresses at once

| | Batch | Bulk file |
|---|---|---|
| Endpoint | `POST /api/v1/verify/batch` | `POST /api/v1/bulk` (file upload) |
| Size | up to 200 addresses | up to 50,000 rows (1,000 on the Free plan), 25 MB, CSV / TXT / XLSX |
| Runs | while the request waits (about 25 seconds of mail-server time at most) | in the background; the page polls for progress |
| Engine | the bulk engine (section 7) | the bulk engine (section 7) |
| Duplicates | removed before charging | removed before charging |
| Result | JSON list | downloadable CSV and Excel files, plus an optional webhook |

Both use the same checks and the same scoring as a single address. Only the order of work changes, so that large lists finish quickly.

### 2.3 Outside systems the checks contact

| What is asked | Who is asked | How | Used for |
|---|---|---|---|
| "Does this domain exist? What are its MX hosts? What IPs do they have?" | DNS resolvers (the server's default, or `DNS_NAMESERVERS`) | DNS queries over UDP/TCP 53 | Domain and MX check |
| "Will you accept mail for this mailbox?" | The domain's own mail server (its MX host) | SMTP on **port 25** (`SMTP_PORT`) | Mailbox probe and catch-all |
| "When was this domain registered?" | `rdap.org` (redirects to the official registry) | One HTTPS request, timeout 2–4 seconds | Domain age (information only, single checks only) |

**No email is ever sent.** The SMTP conversation stops before the message part (see 3.5).

---

## 3. The checks, one by one

### 3.1 Syntax: is it written like an email address?

**Code:** `services/syntax_check.py`, using the `email-validator` library with deliverability checks off.

- Empty → invalid ("Email address is empty").
- Longer than 254 characters (`max_email_length`) → invalid.
- Otherwise the library checks the address against the email standards (RFC 5321/5322): the parts before and after the `@`, allowed characters, dot placement and international domain names. It also produces a **normalized** form (for example, the domain in lowercase).
- **Gmail usernames** (`gmail.com`, `googlemail.com`) may only contain letters, numbers and dots; anything after `+` is a free tag. `john_doe@`, `john-doe@` or `josé@gmail.com` can never exist, so they are invalid without any probe. Nor can names shorter than 6 or longer than 30 characters (`test@gmail.com`).
- **Outlook, Yahoo, iCloud and AOL names** may also contain `-` and `_`, but nothing else, so `o'brien@outlook.com` is invalid.

**International addresses** are supported: domains in other scripts (`test@münchen.de`, `用户@例子.广告`) and mailbox names with accented or non-Latin letters (`josé@empresa.es`). See 3.5 for how they are checked.

If syntax fails, **nothing else runs**. The result is **Invalid, score 0, high confidence**, with the library's explanation as the reason.

### 3.2 Domain and MX: does the domain exist and accept mail?

**Code:** `services/dns_check.py`. Resolver settings are in `services/dns_resolver.py`: a 3-second timeout (`DNS_TIMEOUT_SECONDS`) and EDNS0 so large answers fit in one packet.

What happens:

1. **Ask for the domain's MX records** (the list of mail servers, in priority order).
2. If the MX answer is **empty with a "null MX"** (RFC 7505: "this domain accepts no mail") → domain OK, **no MX**.
3. If there are MX hosts, check **up to 3** of them. **At least one must resolve to a public IP address.** This catches parked domains whose mail server points at `localhost`, private addresses or names that do not exist.
   - Lookup errors on those hosts (timeouts) are *not* counted against the address: it is treated as reachable.
4. If the domain has **no MX records at all**, fall back to its plain address (A, then AAAA record). Mail standards allow delivering to the domain itself. A public IP → MX OK.
5. Errors are sorted into **definite** and **inconclusive**:

| DNS answer | Result | Effect |
|---|---|---|
| Domain does not exist (NXDOMAIN) | domain fails | **Invalid** |
| Null MX / no usable mail host / no A record | domain OK, MX fails | **Invalid** |
| Timeout, "no nameservers", other lookup failure | **inconclusive** | **Unknown** (credit refunded), unless other signals decide |

Definite answers are cached for 60 seconds. Inconclusive ones are never cached, so a retry asks again.

### 3.3 Disposable: is it a throwaway inbox?

**Code:** `services/disposable_check.py`, data in `app/data/disposable_domains.txt` (about 17,000 domains and throwaway mail servers, from three public lists; refresh weekly with `scripts/update_disposable_domains.py`).

Two ways to be flagged:

- **The domain is on the list**, or is a subdomain of a listed domain (for example `x.mailinator.com`).
- **Its mail servers belong to a known throwaway service.** This catches brand-new disposable domains that are not on the list yet. A safety list of large real providers (Google, Microsoft, Zoho, Amazon SES, …) can never be flagged this way.

Disposable addresses are **not probed** over SMTP. The probe is unnecessary, and it would count against our server's reputation.

### 3.4 Role and do-not-mail addresses

**Code:** `services/role_check.py`, data in `app/data/role_prefixes.txt` (about 360 entries such as `admin`, `info`, `support`, `finance`, `legal`, `hr`, `noreply`…).

- **Role address:** the part before the `@` (ignoring any `+tag`) matches the list. Dots, dashes and underscores are ignored, so `customer.service` matches `customerservice`. These inboxes are usually shared by a team and often complain or unsubscribe.
- **Do not mail:** `noreply`, `no-reply`, `donotreply`, `mailer-daemon`, `bounce(s)`, `unsubscribe`.
- **Possible spam trap:** `abuse`, `spam`, `spamtrap`, `honeypot`, `trap`, `blackhole`, `devnull`.

All three are treated as role addresses for scoring. Role mailboxes are probed like any other, so a closed `info@` is **Invalid**; do-not-mail and trap names are **not probed**. The do-not-mail and trap cases also get their own sub-status (`do_not_mail`, `possible_trap`).

### 3.5 Mailbox probe (SMTP): does this exact mailbox exist?

**Code:** `services/smtp_check.py` handles the conversation. `services/provider_policy.py` decides who can be probed and how to read their answers.

**When it runs:** only if syntax passed, the domain has a usable mail server, and the address is **not** disposable, do-not-mail or a possible trap. It is also turned off when `SMTP_CHECK_ENABLED=false`.

**The conversation** (the same steps a real email starts with, minus the message):

```
connect to the MX host on port 25        (timeout 10 s, SMTP_TIMEOUT_SECONDS)
← 220 greeting
→ EHLO verify.vali-mail.app              (SMTP_HELO_HOST)
→ MAIL FROM:<verify@vali-mail.app>       (SMTP_MAIL_FROM)
→ RCPT TO:<the address being checked>
← the server's answer   ◄── this is what we read
→ QUIT                                   (no DATA: nothing is ever sent)
```

It tries the MX hosts in priority order, up to 3 (`SMTP_MAX_MX_ATTEMPTS`), and stops at the first clear answer.

**International addresses:** an international domain is sent in its ASCII (punycode) form, `münchen.de` → `xn--mnchen-3ya.de`, as every mail server expects. A mailbox name with non-ASCII letters (`josé@…`) needs the server to support SMTPUTF8 (RFC 6531). We declare it only for those addresses, and only when the server offers it. A server without it cannot receive mail for that name, so the result is **Unknown** with that explanation.

**Providers that are never probed**, because a probe would mislead:

| Kind | Examples | Why | Result |
|---|---|---|---|
| **Probe-blocking providers** | Gmail, Outlook/Hotmail/Live, iCloud, Proton, Zoho, GMX, Yandex, QQ, Rediffmail, Fastmail… (full list in `provider_policy.py`) | They refuse or throttle checks from servers with no sending history. A refusal says nothing about the mailbox. | "Not probed": judged on syntax, DNS and MX alone. You can opt specific ones back in with `SMTP_PROBE_MAJOR_PROVIDERS` if you run from a clean IP with matching reverse DNS. |
| **Accept-all providers** | Yahoo, AOL, Ymail, Verizon, AT&T, Sky… and any domain whose mail is hosted on Yahoo's servers | They say "OK" to every address and bounce unknown ones later, so "OK" means nothing. | "Not probed", same as above |

**How the server's answer is read** (`classify_rcpt_response()` and `classify_smtp_reject_text()`):

| Server answer | Read as | Trusted? |
|---|---|---|
| **2xx** (250 OK) | **accepted** | Yes: supporting evidence the mailbox exists |
| **5xx** with code 5.1.1, 5.1.2, 5.1.6, 5.1.10, or text like "user unknown", "no such user", "mailbox not found", "does not exist", or the same in German, French, Spanish, Portuguese, Italian, Dutch or Russian ("Benutzer unbekannt", "utilisateur inconnu", "el usuario no existe", "usuário inexistente", "utente sconosciuto", "onbekende gebruiker", "пользователь не найден") | **rejected: mailbox does not exist** | Yes |
| **5xx** with 5.2.2 or "mailbox full", "over quota" | **rejected: mailbox full** | Yes |
| **5xx** with 5.2.1 or "account disabled" | **rejected: mailbox disabled** | Yes |
| Microsoft 365 "5.4.1 Recipient address rejected: Access denied" | **rejected: mailbox does not exist** (this is how Microsoft 365 says it) | Yes |
| Yandex "5.7.1 No such user!", from Yandex's own servers (Yandex 360 business domains) | **rejected: mailbox does not exist** (Yandex's wording; from any other server a 5.7.x stays a policy refusal) | Yes |
| The bare RFC wording "Requested action not taken: mailbox unavailable" (Outlook.com, GMX) | **ambiguous**: the standard uses it for both "no such mailbox" and "refused for policy" | No → **Unknown** |
| **5xx** with 5.7.x, or text about our IP, blocklists, reputation, rate limits, reverse DNS, "spam", "policy" | **refused for policy**: about *us*, not the mailbox | No → **Unknown** (`antispam_system`), refunded |
| **5xx** with nothing recognizable | **ambiguous** | No → leads to **Unknown** |
| **4xx** (try later, greylisting) | **temporary** | No → **Unknown** (`greylisted`). Bulk retries twice, see 7. |
| Connection refused, no greeting, timeout, our sender address refused | **check failed on our side** | No → **Unknown** (`failed_smtp_connection`, `timeout_exceeded`, `antispam_system`), refunded |

Two rules protect accuracy:

- The standard status code (like `5.1.1`) is read **before** the text, and a keyword never overrides a clear code.
- Text that points at *our* server (blocklist, IP, rate limit) wins even over a mailbox-looking code. Being blocked is not proof that the mailbox is missing.
- Foreign-language phrases name the *user* or *recipient* ("Benutzer unbekannt"), never a bare "unknown". "Absender unbekannt" means *sender* unknown, which is about us.

Every row above is a real reply from that mail system, kept as a test in `backend/tests/test_smtp_reply_classification.py`.

**Why 10 seconds:** many self-hosted servers deliberately delay their greeting to catch spam bots (Postfix's postscreen waits about 6 seconds), so a shorter timeout wrongly gives up on them.

**Caching:** trusted answers are kept for 5 minutes. A mail host that does not answer on port 25 is remembered as "dead" for 10 minutes, so the next address does not wait for the same timeout again.

### 3.6 Catch-all: does the domain accept anything?

**Code:** `services/catchall_check.py`; in bulk, inside `probe_domain_session()`.

Some company mail servers accept **every** address at their domain, real or not. On those domains, "the server said OK" proves nothing.

How it is detected: the system asks the same server about a deliberately impossible mailbox, such as `vm-probe-k3j9x0a8q2m1z7c4@thatdomain.com`.

- Server **accepts** the fake address → **catch-all** (risky).
- Server **rejects** it → **not catch-all**, so an "accepted" for the real address can be trusted.
- Anything else → **catch-all unknown**.

In a single check, this only runs after the real address got a clear accept or reject. The answer is cached for 5 minutes per domain.

For catch-all addresses there is also a **catch-all score from 1 to 10**: a guess at how likely the address belongs to a real person (`catch_all_quality_score()` in `validator.py`).

- **Higher:** name-like local parts (`priya.sharma`), and business mail hosts (Google Workspace, Microsoft 365, Zoho, Proofpoint, Mimecast).
- **Lower:** long digit runs, random-looking strings, role addresses and disposable domains.

### 3.7 Extras (information, mostly not part of the verdict)

**Code:** `services/enrichment.py`.

| Field | How it is worked out | Affects the verdict? |
|---|---|---|
| `did_you_mean` (typo) | A built-in list (`gmial.com` → `gmail.com`, `hotmial.com` → `hotmail.com`…). Otherwise, the domain is within 2 edits of a free provider. A domain that really receives mail only counts if it is 1 edit (two swapped letters are one) from a big provider such as Gmail, Yahoo, Hotmail, Outlook, iCloud or Comcast, or differs only by digits, repeated letters or a `.co`/`.cm` ending, and is not a known real domain (so `ge.com` is never a typo of `me.com`). Disposable domains are never "typos". | **Yes**: −30 points and **Risky** |
| `free_email` | The domain is in `app/data/free_email_domains.txt` (Gmail, Yahoo, Outlook…) | No |
| `smtp_provider` | Recognized from the first MX host's name: google, microsoft, zoho, proofpoint, mimecast, godaddy… | No |
| `mx_record` | The highest-priority MX host | No |
| `firstname`, `lastname` | Guessed from local parts like `john.doe` or `john_doe` | No |
| `domain_age_days` | Registration date from `rdap.org`. Skipped for free providers and in bulk, cached for 7 days. | No |

---

## 4. From checks to a verdict: scoring

**Code:** `services/scoring.py` → `compute_score()`.

### 4.1 Points

Every address that passes syntax and has an existing domain starts at **100**. Points are taken off for each concern. Each deduction becomes a line in **`score_reasons`**, which is the "why" shown to the user. The first line becomes the headline `reason`.

| Signal | Points |
|---|---|
| Bad syntax | score is **0**, stop |
| Domain does not exist | score is **0**, stop |
| DNS inconclusive | −25 |
| No usable MX (definite) | −50 |
| MX could not be confirmed (DNS inconclusive) | −20 |
| Disposable domain | −35 |
| Role / do-not-mail / trap address | −10 |
| Likely typo of a big provider | −30 |
| Server confidently says mailbox does not exist / is full / is disabled | −45 |
| Server rejected, but vaguely | −25 |
| Server accepted, but not as a trusted signal | −25 |
| Server accepted (trusted) | 0 |
| Mailbox not probed by design (Gmail/Yahoo-type provider, checks turned off, disposable/role, decided by the user's list) | −10 |
| Mailbox check failed on our side (our IP refused, port 25 blocked, timeout, bulk time limit) | −25 |
| Server answered inconclusively (greylisting, unclear 5xx) | −25 |
| Catch-all domain | −20 |
| Accepted, but catch-all could not be checked | −10 |

The score is kept between 0 and 100.

### 4.2 Status: rules applied in this order

The first rule that matches wins:

1. **Invalid** (high confidence): the server *confidently* said the mailbox does not exist, is full or is disabled, **or** the domain definitely has no usable mail server. (Bad syntax and missing domains already stopped earlier as Invalid.)
2. **Unknown**: DNS was inconclusive and the domain could not be confirmed.
3. **Risky** (medium confidence): disposable, role, catch-all **or** likely typo.
4. **Valid, high confidence**: the server accepted this exact mailbox, the domain is *not* catch-all, and the score is 80 or more.
5. **Valid, medium confidence**: domain and MX are verified, the domain is not catch-all, and either:
   - the mailbox is not probed **by design** (Gmail, Outlook.com, Yahoo… or checks turned off), or
   - the server accepted it but catch-all could not be checked.

   A check that **failed on our side** (our IP refused, port 25 blocked, timeout, bulk time limit) never counts here: it is **Unknown** and refunded.

   The score must also be 80 or more. This is how commercial validators classify Gmail and Outlook addresses. You can turn it off with `VALID_REQUIRES_SMTP_CONFIRMATION=true` (strict mode), which makes those addresses **Unknown** instead.
6. **Risky**: as 4 or 5, but the score is under 80.
7. **Unknown**: anything else: a server that answered unclearly, or a check that failed on our side.

### 4.3 The other output fields

| Field | Values | Rule |
|---|---|---|
| `send_recommendation` | `safe_to_send` / `caution` / `do_not_send` | Valid → safe, Invalid → do not send, Risky and Unknown → caution |
| `risk` | `low` / `medium` / `high` / `unknown` | Valid → low. Invalid → high. Risky → medium if score ≥ 50, otherwise high. Unknown → unknown. |
| `confidence` | `high` / `medium` / `low` | **High:** a mail server or DNS gave a definite answer. **Medium:** decided without probing the mailbox, or a risk flag decided it. **Low:** unknown. |
| `verification_gates` | 7 checklist items | **Required:** syntax, domain, MX. **Advisory:** not disposable, not role, not catch-all, SMTP response. Each is `pass` / `fail` / `unknown`. |

### 4.4 Worked examples (produced by running the scoring code)

| Situation | Status | Confidence | Score | Main reason |
|---|---|---|---|---|
| `john@@example.com` (bad syntax) | Invalid | high | 0 | Invalid email syntax |
| Domain does not exist | Invalid | high | 0 | Domain/DNS check failed |
| Domain has no mail server / null MX | Invalid | high | 40 | No usable MX records |
| DNS timed out | Unknown | low | 45 | DNS lookup inconclusive |
| Company server accepted, domain not catch-all | **Valid** | **high** | 100 | Server accepted recipient |
| Company server accepted, catch-all not checkable | Valid | medium | 90 | Catch-all status could not be confirmed |
| Server: "550 5.1.1 user unknown" | Invalid | high | 55 | Mailbox does not exist |
| Server: "552 5.2.2 mailbox full" | Invalid | high | 55 | Mailbox is full |
| `someone@gmail.com` (Gmail is not probed) | Valid | medium | 90 | Provider does not allow mailbox probing |
| Our server cannot reach port 25 | Unknown | low | 75 | Could not connect to the mail server on port 25 |
| Mail server did not answer in time | Unknown | low | 75 | Mail server did not answer in time |
| Microsoft 365: "550 5.7.1 … blocked using Spamhaus" (our IP) | Unknown | low | 75 | Mail server refused the check (our IP or reputation) |
| Microsoft 365: "550 5.4.1 Recipient address rejected: Access denied" | Invalid | high | 55 | Mailbox does not exist |
| Greylisted (4xx) or unclear 5xx | Unknown | low | 75 | SMTP response was inconclusive |
| Catch-all domain (bulk) | Risky | medium | 70 | Possible catch-all domain |
| Throwaway domain | Risky | medium | 55 | Disposable/temporary email domain |
| `info@company.com` | Risky | medium | 80 | Role-based address prefix |
| `someone@gmial.com` | Risky | medium | 60 | Domain looks like a typo |
| Gmail with strict mode on | Unknown | low | 90 | Provider does not allow mailbox probing |

---

## 5. Sub-status: the precise label

Alongside the status, `sub_status` names the exact situation. It is shown in the results file and the API.

| Sub-status | Meaning |
|---|---|
| `failed_syntax_check` | Not a well-formed address |
| `possible_typo` | Looks like a misspelled big provider (see `did_you_mean`) |
| `no_dns_entries` | Domain does not exist |
| `does_not_accept_mail` | Domain has no usable mail server |
| `disposable` | Throwaway inbox service |
| `previously_bounced` / `previously_delivered` | Decided by the customer's own campaign results (Settings → Campaign results) |
| `role_based` / `role_based_catch_all` | Shared inbox, possibly on a catch-all domain |
| `do_not_mail` / `possible_trap` | `noreply@`-type address / likely spam trap |
| `accept_all` | Catch-all domain |
| `mailbox_not_found` / `mailbox_full` / `mailbox_disabled` | What the mail server said |
| `mailbox_accepted` | Server accepted it and the domain is not catch-all |
| `mailbox_acceptance_unconfirmed` | Server accepted it, but the catch-all test was inconclusive |
| `mailbox_not_probed` | Valid on syntax, DNS and MX; the mailbox itself was not probed |
| `antispam_system` | The mail server refused our check because of our IP or reputation (e.g. Spamhaus); says nothing about the mailbox |
| `greylisted` | The server said "try again later" |
| `timeout_exceeded` / `failed_smtp_connection` / `mail_server_did_not_respond` | Why the probe produced nothing (`timeout_exceeded` also covers rows the bulk time limit cut off) |
| `mail_server_temporary_error` | DNS was inconclusive |
| `blocked_by_your_list` / `allowed_by_your_list` | The user's own list decided (section 6) |

---

## 6. The user's allow and block lists

**Code:** `services/address_rules.py`, applied after the checks.

Each user can list exact addresses or whole domains:

- **Block list match** → **Invalid**, score 0, do not send, reason "On your block list".
- **Allow list match** → **Valid**, score at least 95, safe to send, reason "On your allow list".
- An exact address beats a domain, and block beats allow.
- In bulk, listed addresses skip the mailbox probe, because the answer is already decided.

---

## 7. Bulk: the same rules, organised for speed

**Code:** `services/bulk_engine.py` and `api/bulk.py`.

Checking 50,000 addresses one by one would take hours, mostly waiting on mail servers. The bulk engine reaches the **same verdicts** by grouping the work:

1. **Read the file** (CSV / TXT / XLSX, `services/bulk_input.py`). Remove duplicates case-insensitively, keeping the first occurrence. **Charge** 1 credit per unique row, up front.
2. **Syntax** for every row. Bad rows are finished immediately.
3. **DNS once per domain, not once per row**, 64 domains in parallel. Inconclusive DNS answers get one retry.
4. **Finish everything that needs no mail server:**
   - no MX
   - disposable
   - role
   - allow / block list matches
   - providers that are never probed (Gmail, Yahoo…)
5. **One mail-server session per domain**, many `RCPT TO` questions on one connection: up to 25 per transaction, up to 3 parallel sessions per domain, at most 10 at once per provider (so we are not blocked by Microsoft or Google). Each provider has its own queue, so a list dominated by one provider (say 5,000 Microsoft 365 domains) never holds up the other domains. In a benchmark with 1,000 shared-provider and 1,000 self-hosted domains under a short time limit, all 1,000 self-hosted domains were checked, against 626 before this scheduling. The **catch-all test runs first** on each domain. If the domain is catch-all, the rest of its addresses are not probed, because the answers would mean nothing.
6. **Greylisting:** addresses that got "try again later" (4xx) are asked again after 120 seconds (`BULK_GREYLIST_RETRY_DELAY_SECONDS`) and after 330 seconds (many servers insist on 5 minutes), if there is time. The catch-all test is repeated too, with the same made-up address.
7. **Safety limits:**
   - a 15-minute mail-server time budget per job (`BULK_SMTP_TIME_BUDGET_SECONDS`)
   - a **port-25 circuit breaker**: if 12 connections fail and none succeed, probing stops for the job (see 10)
   - "dead" hosts are skipped
   - a reconnect when a server says 421 ("slow down")
   - at most 2 jobs run at a time
8. **Results:** saved in batches with live progress. When the job finishes:
   - **CSV** and **Excel** files are written. The Excel file has a summary sheet and separate Valid, Risky, Invalid and Unknown sheets.
   - **Unknown rows are refunded.**
   - Rows that were never processed are refunded, if the job is cancelled or fails.
   - The optional webhook is called.

Results-file columns:

| Group | Columns |
|---|---|
| Identity | `email`, `normalized_email` |
| Verdict | `status`, `confidence`, `score`, `risk`, `send_recommendation`, `sub_status`, `reason` |
| Checks | `syntax_valid`, `domain_valid`, `mx_valid`, `disposable`, `role_based`, `free_email`, `catch_all`, `catch_all_score`, `smtp_status`, `smtp_confident`, `smtp_detail` |
| Extras | `did_you_mean`, `mx_record`, `smtp_provider`, `verified_at` |

---

## 8. Credits and fair billing

**Code:** `services/credits.py`; rules in `docs/credits.md`.

- **Cost:** a single or batch check costs 1 credit (`CREDIT_COST_VERIFY`); each bulk row costs 1 credit (`CREDIT_COST_BULK_ROW`).
- **Charged first:** credits are taken **before** the work. At zero, the request is refused with 402.
- **Refunds:**
  - **Unknown** results are refunded (`CREDIT_REFUND_UNKNOWN=true`).
  - Bulk **duplicates** are never charged.
  - Requests that **fail** are refunded in full.
  - **Unprocessed** bulk rows are refunded (cancelled or failed jobs).
- **Who can use it:** the user must have the service granted (all services are on by default) and must have confirmed their own email address (`REQUIRE_EMAIL_VERIFICATION`).

---

## 9. What is stored, and for how long

**Code:** `services/persistence.py`, `services/privacy.py`, `services/retention.py`.

- **Stored:** each result is saved in the `verifications` table.
- **Encryption:** the email address, the reason and the details are **encrypted at rest** (`DATA_ENCRYPTION_KEY`). A one-way "blind index" lets the system look an address up without storing it in readable form.
- **Bulk rows are kept small:** status, reasons and sub-status only. The full detail lives in the results file.
- **Files:** uploaded lists and result files are encrypted on disk with the same key.
- **Deletion:** customers see their lists, results and history for **2 days** (`USER_DATA_DAYS`). The admin can download the lists for **7 days** (`ADMIN_DATA_DAYS`); then the files and addresses are deleted. Only the counts for the charts stay, for 30 days (`DATA_RETENTION_DAYS`).

---

## 10. Settings that change the outcome

| Setting | Default | Effect |
|---|---|---|
| `SMTP_CHECK_ENABLED` | `true` | `false` → no mailbox probes at all; addresses on working domains become Valid (medium confidence), even closed mailboxes. **Production on Render's free plan runs with `false`.** |
| `VALID_REQUIRES_SMTP_CONFIRMATION` | `false` | `true` (strict) → only server-confirmed mailboxes are Valid; unprobed ones (Gmail etc.) become Unknown and are refunded |
| `SMTP_PROBE_MAJOR_PROVIDERS` | empty | Comma list of big providers to probe anyway (only from a clean IP with matching reverse DNS) |
| `SMTP_HELO_HOST`, `SMTP_MAIL_FROM` | `verify.vali-mail.app`, `verify@vali-mail.app` | How our server introduces itself. Should match a real domain with proper reverse DNS, or servers refuse us. |
| `SMTP_PORT` | `25` | Port used to talk to mail servers |
| `SMTP_TIMEOUT_SECONDS` | `10` | How long to wait for a mail server |
| `SMTP_MAX_MX_ATTEMPTS` | `3` | MX hosts tried per address |
| `DNS_TIMEOUT_SECONDS` | `3` | How long to wait for DNS |
| `DNS_NAMESERVERS` | system default | Use a specific resolver |
| `MAX_EMAIL_LENGTH` | `254` | Longer addresses are invalid |
| `BATCH_MAX_EMAILS` | `200` | Batch size limit |
| `BULK_MAX_ROWS` / `FREE_BULK_MAX_ROWS` | `50000` / `1000` | Bulk file limits |
| `BULK_SMTP_TIME_BUDGET_SECONDS` | `900` | Mail-server time per bulk job |
| `SMTP_CONTROL_MAILBOXES` | empty | Mailboxes you own at Outlook.com / Hotmail / GMX; see below |
| `DELIVERY_SHARED_MIN_ACCOUNTS` | `0` | From 2 up: delivery results this many customers agree on help every customer |
| `BULK_GREYLIST_RETRY_DELAY_SECONDS` | `120` | Wait before re-asking greylisting servers (again 210 s later) |
| `BULK_SMTP_CIRCUIT_BREAKER_FAILURES` | `12` | Failed connections before deciding port 25 is blocked |
| `CREDIT_REFUND_UNKNOWN` | `true` | Refund Unknown results |
| `RATE_LIMIT_PER_MINUTE` | `120` | Requests per minute per IP |

---

## 11. Honest limits (worth knowing before promising customers anything)

- **Valid does not guarantee the inbox.** Only *sending* proves delivery. The system collects the strongest evidence available without sending.
- **Gmail, Outlook, Yahoo and similar addresses are never mailbox-checked** (by design, see 3.5). They are Valid with **medium** confidence when everything else is fine. A deleted Gmail account will still show as Valid.
- **Port 25 matters most.** Many cloud hosts block outbound port 25 by default. If ours does, company addresses come back **Unknown** (refunded) instead of being confirmed or rejected, and bulk jobs log "port 25 appears blocked". See section 12.
- **Our server's reputation affects answers.** A server on a blocklist (for example Spamhaus) is refused by Microsoft 365 and many others. Those addresses come back **Unknown** (`antispam_system`), never Valid. Home and office internet connections are always on Spamhaus's list of non-server IPs, so local testing shows this for Microsoft-hosted domains.
- **Catch-all domains can't be resolved further.** Every address there is Risky. The catch-all score (1–10) is a best guess.
- **The same catch-all address can score differently in single and bulk checks** (80 vs 70), because bulk skips probing the real address once the domain is known to be catch-all. The **status (Risky) is the same.**
- **Domain age** is shown but does not change the verdict.

---

## 12. Going live with mailbox-level accuracy

### Why no verifier is right 100% of the time

Some answers cannot be known without sending a real email, by anyone, ZeroBounce included:

- **Gmail, Outlook.com and Yahoo** hide or fake mailbox answers from checkers.
- **Catch-all domains** accept every address and sort out real ones later.
- **Greylisting servers** answer "try again later" on first contact.
- **Some servers accept now and bounce later** (forwarding, full inboxes, filters).
- **Mailboxes change.** An address that is valid today can close tomorrow.

Commercial verifiers handle these with the same categories this system uses (catch-all, unknown, "valid but unconfirmed"), plus data from past sends. What *is* achievable is that every answer is honest: **Valid** only when the evidence supports it, and **Unknown** (refunded) whenever we could not get an answer.

### What the server needs

Mailbox-level answers (confirming or rejecting a specific mailbox on a company domain) need all of the following on the machine that runs the API:

1. **Outbound port 25 open.** Render's free plan blocks it, which is why production runs with `SMTP_CHECK_ENABLED=false`. Most VPS and cloud providers block port 25 on new accounts and open it on request once the account is verified; check the provider's current policy before choosing.
2. **A static IP with reverse DNS (PTR)** that points to the name used in `SMTP_HELO_HOST`, and that name pointing back to the IP.
3. **A real domain for `SMTP_HELO_HOST` and `SMTP_MAIL_FROM`.** The defaults (`verify.vali-mail.app`, `verify@vali-mail.app`) do not exist in DNS; many mail servers refuse senders from domains that do not exist. Give the sender domain an MX record and an SPF record that includes the server's IP.
4. **An IP that is not on blocklists.** Look it up at spamhaus.org. Home and office connections are always listed and will be refused by Microsoft 365.
5. **Then turn checks on:** `SMTP_CHECK_ENABLED=true`.

### Checking it

**Admin → Monitoring → Mailbox checks → Run check** tests all of this live:

- checks turned on
- the HELO name and sender domain exist in DNS
- Google's and Microsoft's mail servers answer a check about a made-up mailbox, instead of refusing us or timing out

When it says **Ready**, closed mailboxes on company domains are detected as Invalid.

### On a Hostinger VPS

`deploy/hostinger/` holds the whole production stack (API, Postgres, Caddy with HTTPS). `setup.sh` does the following:

- sets `SMTP_HELO_HOST=mail.<your domain>` and `SMTP_MAIL_FROM=verify@<your domain>`
- tests outbound port 25 and turns mailbox checks off if the port is blocked (otherwise every address would come back Unknown)
- prints the DNS records to add: an A record for the mail name, reverse DNS (PTR, set in hPanel → VPS → Settings), and SPF on your domain including the VPS IP

`SMTP_PROBE_MAJOR_PROVIDERS=gmail.com,googlemail.com` (the default in `deploy/hostinger/.env.example`) makes non-existent Gmail addresses come back Invalid instead of Valid (medium). Empty it if the readiness check does not show Google ✓.

**Outlook.com, Hotmail and GMX** use one wording, "mailbox unavailable", both for a missing mailbox and for refusing our server, so alone it stays Unknown. Create a free Outlook.com account, set `SMTP_CONTROL_MAILBOXES` to its address, and add `outlook.com,hotmail.com,live.com,msn.com` to `SMTP_PROBE_MAJOR_PROVIDERS`. After each such refusal the app asks the same server about your mailbox: if it accepts yours, the other address is Invalid; if it refuses yours too, we are blocked and the result stays Unknown. No mail is sent.

### Delivery results

On catch-all domains and Yahoo no check can tell real from fake; only real mail can. Customers report which addresses bounced or were delivered (**Settings → Campaign results**, or `POST /api/v1/account/delivery-results`):

- **Hard bounce** in the last 180 days → **Invalid** (`previously_bounced`)
- **Delivered** in the last 90 days → **Valid** (`previously_delivered`), unless the address is disposable, role or a typo
- A definite answer from the mail server right now always wins. Soft bounces are ignored.

Only a blind index of each address is stored, and one customer's results never change another's checks unless `DELIVERY_SHARED_MIN_ACCOUNTS` is 2 or more.

### Measuring accuracy

`python scripts/accuracy_test.py list.csv` scores us (and competitors, one column each) on a list whose right answers are known.

---

## 13. File map

| File | Role |
|---|---|
| `backend/app/api/verify.py` | Single and batch endpoints |
| `backend/app/api/bulk.py` | Bulk upload, background job, progress, downloads, refunds |
| `backend/app/services/validator.py` | Runs all checks for one address; builds checks, gates and the catch-all score |
| `backend/app/services/syntax_check.py` | Syntax |
| `backend/app/services/dns_check.py`, `dns_resolver.py` | Domain, MX, mail-host IPs |
| `backend/app/services/disposable_check.py` | Throwaway domains and their mail servers |
| `backend/app/services/delivery_history.py` | Customers' own bounces and deliveries |
| `backend/app/services/role_check.py` | Role, do-not-mail, spam-trap names |
| `backend/app/services/smtp_check.py` | Mail-server conversation, caches, bulk sessions, circuit breaker |
| `backend/app/services/provider_policy.py` | Who not to probe; how to read server replies |
| `backend/app/services/catchall_check.py` | Catch-all test |
| `backend/app/services/smtp_readiness.py` | Admin readiness test: port 25, DNS names, Google and Microsoft live checks |
| `backend/app/services/enrichment.py` | Typo, free provider, mail provider, names, domain age, sub-status |
| `backend/app/services/scoring.py` | Points, status, confidence, send recommendation |
| `backend/app/services/address_rules.py` | User allow / block lists |
| `backend/app/services/bulk_engine.py` | Fast bulk pipeline |
| `backend/app/services/bulk_input.py`, `bulk_results.py` | File reading, de-duplication, CSV / Excel output |
| `backend/app/services/persistence.py`, `privacy.py`, `retention.py` | Saving, encryption, clean-up after 2 / 7 days |
| `backend/app/data/*.txt` | Disposable domains, role names, free providers |
