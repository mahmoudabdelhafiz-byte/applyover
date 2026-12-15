# ApplyOver: a free AI job-application service by Barmageyat

Job seekers register for free and upload their CV once. ApplyOver finds matching vacancies, scores them and writes tailored cover letters. A browser extension then applies to the jobs each user approves.

For Barmageyat, the service builds two assets, each joined only by users who opt in:
- **Talent pool:** fresh IT CVs from people who agreed to be considered for Barmageyat's outsourcing projects.
- **Marketing audience:** users who agreed to hear about other Barmageyat products.

On top of that, an **ads manager** shows Barmageyat product promotions inside the app.

```
 Job seekers ─► applyover.com (FastAPI + SQLite)  ◄─ cron: search · score · email
                 │  accounts, separate consents (EN+AR), encrypted CVs
                 │  shared job pool → per-user matches → AI letters
                 ▼
         ApplyOver browser extension  — fills & submits approved applications in the user's own Chrome
                 │
 Barmageyat admin ─► /admin: talent pool search · Barmageyat ads · audience export · users · audit log
```

---

## 1. Deploy on your VPS (recommended)

Ubuntu or Debian, 1 GB of RAM is enough to start.

```bash
scp ApplyOver.zip root@<vps>:~ && ssh root@<vps>
unzip ApplyOver.zip && cd applyover
bash deploy/install_vps.sh
```

The script installs Python, nginx and certbot, runs the app as a service, and adds the cron jobs. Then finish these steps:

1. Point a DNS record (for example `applyover.com`) at the VPS.
2. Edit `/opt/applyover/.env`:
   - `BASE_URL`
   - `LLM_API_KEY`: a free Gemini key from aistudio.google.com
   - `SMTP_*`
   - `SECRET_KEY` and `ENCRYPTION_KEY` were generated for you.
3. Run `certbot --nginx -d applyover.com` to turn on HTTPS.
4. Run `cd /opt/applyover && sudo -u applyover .venv/bin/python cli.py create-admin you@barmageyat.net`.
5. Run `systemctl restart applyover`, open the site and sign in.

> **Back up `ENCRYPTION_KEY` somewhere safe.** CVs and users' API keys are encrypted with it. If you lose it, stored CVs cannot be read.

**Email:** for verification, password reset, contacting candidates and email applications, use a transactional email service with a free tier, such as Brevo, Mailjet or Amazon SES. Your shared-hosting mailbox tends to land in spam.

### Start on MochaHost shared hosting (cPanel)

ApplyOver runs fine on shared hosting for the first few hundred active users. The browser extension does the
form-filling on each user's own computer, so the server only needs Python, SQLite, cron and outbound HTTPS.

1. **Domain and SSL.** Add `applyover.com` in cPanel (Domains) and let AutoSSL issue the certificate.
2. **Upload the code** to `~/applyover` (outside `public_html`), with SSH: `git clone https://github.com/<you>/applyover ~/applyover`,
   or upload the zip with File Manager and extract it there.
3. **Setup Python App** → Create application: Python **3.11** (or 3.12, at least 3.10), Application root `applyover`,
   Application URL `applyover.com`, Startup file `passenger_wsgi.py`, Entry point `application`. Create.
4. **Install packages.** Copy the "Enter to the virtual environment" command from the top of that page, run it over SSH,
   then `pip install -r requirements.txt`. (Without SSH: put `requirements.txt` in the box on the same page and click Run Pip Install.)
   cPanel overwrites `passenger_wsgi.py` with its own template when the app is created (or its settings change), which
   gives "Internal Server Error" (RecursionError in `stderr.log`). Restore it with `git checkout -- passenger_wsgi.py`.
5. **Settings.** `cp .env.example .env`, then `python cli.py gen-keys` and paste both keys into `.env`. Fill in
   `BASE_URL=https://applyover.com`, `COOKIE_SECURE=1`, the AI key, SMTP and (later) Paddle. Then `chmod 600 .env`.
6. **Check everything:** `python cli.py check`. Fix any `FAIL` lines (it tests Python, keys, the private data folder,
   database, outbound access to job sources, the AI key, the email login and Paddle).
7. **Admin account:** `python cli.py create-admin you@yourcompany.com`, then click **Restart** in Setup Python App.
8. **.htaccess:** paste `deploy/shared-hosting/htaccess-top.txt` at the top of the domain's `.htaccess` (https + no-www redirect).
9. **Cron jobs:** add the lines from `deploy/shared-hosting/cron-cpanel.txt` in cPanel → Cron Jobs.
10. **Email deliverability:** in cPanel → Email Deliverability, make sure SPF and DKIM for `applyover.com` are valid and add
    a DMARC record (`v=DMARC1; p=none; rua=mailto:...`). If verification emails still land in spam, use a transactional
    service's SMTP (for example Brevo or Amazon SES) in `.env` instead of the hosting mailbox; no code change needed.

After code updates: `git pull` (or re-upload), `pip install -r requirements.txt` if it changed, then **Restart** the app.

**When to move to the VPS:** the site gets slow, cPanel shows CPU/memory limits being hit (Resource Usage), or you pass a few
hundred daily active users. The same folder moves as-is (section 1 above); copy the `data/` folder and `.env` with it.

## 2. Cron jobs (`deploy/crontab.txt`)

| When | Task | What it does |
|---|---|---|
| Daily 05:15 | `cli.py search` | Collects the most common target titles across all active users, fetches each source **once** into a shared job pool, then creates matches for every user |
| Every 15 min | `cli.py score` | AI-scores matches round-robin (a fair share per user), writes letters, moves jobs to "To review" |
| Every 30 min | `cli.py email` | Sends approved email applications from the service mailbox, with replies going to the user |
| Daily 03:00 | `cli.py backup` | Safe database copy in `data/backups/`, one per weekday |

## 3. The browser extension

Users download it from **Settings & privacy → Browser extension** (`/static/applyover-extension.zip`). They load it unpacked in Chrome or Edge, then paste a connection code.

- **Approved jobs:** it fills and submits them automatically every minute.
  - Greenhouse, Lever, Ashby and Workable forms are submitted by the extension.
  - LinkedIn Easy Apply is filled step by step, and the user clicks the final Submit.
  - Other sites are filled and left for the user to finish.
- **✍️ Fill this page:** fills any application form the user has open.
- **⭐ Save this job:** saves any job page (LinkedIn, Bayt, GulfTalent, company sites) to the dashboard, with a cover letter ready to use.
- **Ads:** shows an `extension_popup` Barmageyat ad.

**Chrome Web Store:** publishing removes the "developer mode" step for users. It needs a one-time developer account fee, and Google reviews extensions that request access to all sites, so explain in the listing that the extension fills job application forms on any careers site. The source is in `extension/`. After editing it, rebuild the zip:
`cd extension && zip -r ../app/static/applyover-extension.zip .`

## 4. Admin panel (`/admin`)

| Tab | What you can do |
|---|---|
| **Overview** | Users, CVs, talent-pool and marketing opt-ins, applications, ad views, clicks and click-through rate, recent background runs, run tasks now |
| **Talent pool** | Search by skills, years, location and availability ("open to"). Contact details stay hidden until you click **Show contact details**. Download the CV, add pipeline notes (shortlisted, interviewing, placed), and email the candidate through the platform. |
| **Barmageyat ads** | Create, edit, pause and delete promotions: product, title, text, image (upload or URL), link, button text, start and end dates, weight, and audience (`all`, or only `marketing` / `talent_pool` opt-ins). Views and clicks are tracked. |
| **Users** | Search, disable or enable accounts, grant or remove admin |
| **Audience** | CSV of marketing opt-ins, each row with a personal unsubscribe link. Also a CSV of the talent pool. |
| **Audit log** | Every talent search, profile view, contact reveal, CV download, contact email, export and admin change, with time, admin and IP |

**Ad placements:**
- `dashboard_banner`: the top of the user dashboard
- `job_panel`: inside job details
- `sidebar_card`: on the Profile page
- `landing_page`: the public home page
- `extension_popup`: inside the extension

## 5. Privacy and compliance built in
- **Three separate consents** at sign-up, in English and Arabic, all unticked by default:
  1. Service (required)
  2. Talent pool (optional)
  3. Marketing emails (optional)

  Every choice is recorded with time, wording version, IP and browser. Users can change the optional ones any time, and withdrawal takes effect immediately.
- **Talent pool access** only shows users who opted in and verified their email. Contact details are hidden by default, and every access is logged.
- **Encryption:** CV files, CV text and users' own AI keys are encrypted at rest. Passwords are hashed (PBKDF2).
- **User rights:** users can download everything as JSON, and **Delete account** removes everything. Only a hash of the email is kept as proof of deletion.
- **In-app ads** are disclosed in the consent wording and the Terms. Ads only link to Barmageyat products, and no personal data goes to anyone.

**Before launch:**
- [ ] Have an Egyptian data-protection lawyer review `app/consent.py` and `app/templates/legal.html`. Barmageyat is registered in Egypt, and Egypt's data protection law requires licences for direct electronic marketing and for transfers abroad. Check which apply, given where your VPS is hosted.
- [ ] Create the `privacy@barmageyat.net` mailbox named in the Privacy Policy.
- [ ] If you change the consent wording, bump `consent_version` in `config.yaml`.
- [ ] Keep the LinkedIn behaviour as it is: the final click stays with the user.

## 6. Keeping it free: AI cost controls

Most features use **no AI at all**:
- keyword matching
- skill extraction, done once per job and shared by all users
- per-job skill gaps
- the CV check score
- market gap analysis
- the learning plan
- skill re-scoring

AI is spent only where it adds real value, and every call is capped:

| Control | Default | Setting |
|---|---|---|
| AI scoring only for strong keyword matches, limited per user per day | 10 jobs, keyword score of 40 or more | `ai_scores_per_user_per_day`, `ai_score_min_keyword` |
| Cover letters written **only when a user opens or approves a job**, then kept | — | — |
| Answers to application-form questions saved to the profile and reused (users can edit them on their Profile page) | — | — |
| Per-user daily AI allowance on the shared key | 25 | `ai_calls_per_user_per_day` |
| **Global daily cap** on the shared key, across all users | 1000 | `ai_calls_global_per_day` |
| Automatic switch to a second provider when the first hits its limit | Gemini 3.1 Flash-Lite, then Groq gpt-oss-120b | `LLM_FALLBACK_*` in `.env` |
| Users can add their own free key (encrypted), which takes them off your allowance | — | Settings page |

When any limit is reached, the app keeps working with keyword scores and template letters. Admin → Overview shows AI calls today against the cap, the top users and the last 14 days.

## 6b. CV check and skills (free, no AI)
The **CV check & skills** tab gives each user:
- **CV check score (0–100)** covering contact details, length, standard sections, measurable results, action verbs, dates and gaps, the keywords employers ask for, skills missing from the CV file, and unnecessary personal details. Each failed check comes with a tip and examples taken from their own CV.
- **Skills employers ask for:** skills counted across every job the user matched. The user marks each skill as **I have this** (added to their profile, and job scores update instantly), **Learn it** (goes to the learning plan) or **Not relevant**.
- **Learning plan:** free courses and certification links for each skill they choose to learn. Curated links live in `app/learning.yaml` (edit freely). Skills not listed there get search links.

Skills are recognised with the dictionary in `app/skills.py`. Add skills or alternative names there as you find them in real job posts.

## 6c. Job-preferences questionnaire and internal analytics

**For users:** after uploading a CV, users get six quick questions in English and Arabic. They can edit the answers any time from the Profile page.
1. Desired job titles and seniority
2. Work type (remote, hybrid or on-site)
3. Employment type
4. Target countries, plus where they live now
5. Expected salary and currency (optional)
6. When they can start, and whether they would relocate

The answers immediately tune the user's own search: titles, locations, "open to" and expected salary.

**For Barmageyat only (Admin → Analytics):**
- **Headline figures:**
  - respondents
  - % wanting remote, % remote only, % open to on-site
  - median expected salary (converted to USD per month)
  - top target country
  - % willing to relocate, % available now
- **Breakdowns:** work type, employment type, seniority, target countries, job families (job titles are grouped automatically), availability and relocation.
- **Expected salary:** quartiles by job family, by family and level, by target country and by work type.
- **Other:** the most wanted job titles, "lives in → wants to work in" routes, and weekly answers.
- **Filters:** country, job family, level, work type and time period. **CSV export** is recorded in the audit log.

**Privacy by design:**
- Only group totals are shown, never individual answers.
- Groups with fewer than `analytics.min_group_size` (5) people are hidden. If the filters narrow the data below 5 people, no figures appear at all.
- Expected salary is optional.
- The consent wording and the Privacy Policy say that answers are used for anonymous, aggregated statistics. Have your lawyer check this wording too.
- People in the talent pool also show their preferences (expected salary, availability) on their talent profile. They agreed to Barmageyat viewing their profile when they joined the pool.

Salaries are compared in USD using approximate rates in `app/questionnaire.py`. Gulf currencies are pegged. Update EGP and other floating currencies with `fx_to_usd` in `config.yaml`.

## 6d. B2B outsourcing leads (Admin → Leads)

Companies advertising IT roles are potential outsourcing customers. The Leads tab groups the **public** job pool by company and scores each one from 0 to 100, with no AI:

| Part | Max | What it measures |
|---|---|---|
| Hard to fill | 30 | Longest time a role has stayed open, with a bonus if a role was re-posted |
| Volume | 25 | Number of open roles (a team build-out) |
| Talent fit | 25 | Talent-pool candidates (opted in and verified) who have at least half of the company's top skills |
| Remote | 10 | Share of remote roles |
| Region | 10 | Target regions (`leads.target_regions`: Gulf, Europe) |

What you can do in the tab:
- **Pipeline:** move each company through new → researching → contacted → meeting → proposal → won, lost or not a fit, with a next-action date, the company website and official contact channel, notes and history.
- **Matching candidates:** the company detail lists the matching talent-pool candidates and links to their talent profiles.
- **Pitch drafts:** "Draft pitch email" uses AI on demand, or a template when AI isn't available. It never names candidates; it only says how many vetted people you have and which skills.
- **Export:** CSV, recorded in the audit log.

**Guard rails:**
- Leads come only from public listings. Jobs users saved with the extension, and who applied where, are never used.
- Each lead shows its sources. Exclude any feed whose terms don't allow commercial use with `leads.excluded_sources`.
- If you use Remote OK data, credit Remote OK with a followable link, as its API terms ask.
- Contact companies through official channels, not recruiters' personal details taken from job ads.

## 6e. Paid plans (Free / Pro) with Paddle

**Plans** are defined in `config.yaml → plans`:
- **Free:** 3 AI match scores a day, 10 AI cover letters a month, 5 auto-applications a day.
- **Pro:** 10 AI match scores a day, 300 AI letters a month, 20 applications a day, plus:
  - interview preparation
  - full salary benchmarks
  - 20 "Find jobs now" refreshes a day

**What users keep without paying:**
- When the AI letters run out, they still get a template letter they can edit.
- Users who add their own free AI key get Pro-level AI limits.
- Privacy features (export, delete, consents) are never paid.

**Paddle setup.** Paddle is the merchant of record, so it handles VAT and sales tax. Start in the sandbox:
1. **Products:** create a sandbox account and product "ApplyOver Pro" with two prices, monthly and a 3-month pass. Add **country price overrides** (for example, lower for Egypt) on each price.
2. **Keys:** in Developer tools → Authentication, create a **client-side token** and an **API key**.
3. **Webhook:** in Developer tools → Notifications, add the destination `https://<your-domain>/api/billing/webhook/paddle` with the events `subscription.created`, `subscription.updated`, `subscription.canceled`, `subscription.past_due` and `transaction.completed`. Copy its **secret key**.
4. **Configure ApplyOver:**
   - In `.env`, set `PADDLE_ENV=sandbox`, `PADDLE_CLIENT_TOKEN`, `PADDLE_API_KEY` and `PADDLE_WEBHOOK_SECRET`.
   - In `config.yaml → billing.prices`, paste the two price IDs (`pri_...`).
5. **Test:** pay with Paddle's test cards. The plan switches to Pro within seconds through the webhook. Then repeat with live keys and `PADDLE_ENV=live`.

**How it works:**
- **Checkout:** Paddle's checkout opens over the page, with prices shown in the buyer's currency.
- **Billing changes:** the **Manage billing** button opens Paddle's customer portal, where users change their card, download invoices or cancel.
- **Webhooks:** each is checked with an HMAC-SHA256 signature and processed only once, even if Paddle sends it twice.
- **Cancellation:** a cancelled user keeps Pro until the end of the period they paid for.
- **Admin → Billing:** revenue by month and currency, subscriptions, and conversion. **Users → Give Pro** grants Pro for free (testers, partners, promotions); this is audited and can be revoked.

**Adding another provider (for example, Paymob for EGP):** implement the `Provider` class in `app/billing.py` (`client_config`, `verify`, `handle`, `portal_url`) and register it in `PROVIDERS`. The rest of the app doesn't change.

## 6f. SEO (search engines and AI search)

Public pages are rendered on the server, so search engines and AI crawlers see all the content without running JavaScript.

| Page | URL | Structured data |
|---|---|---|
| Home (English) | `/` | Organization, WebSite, WebApplication (free offer), FAQPage |
| Home (Arabic, right-to-left) | `/ar` | same, in Arabic |
| Pricing | `/pricing` | WebApplication + offers, BreadcrumbList |
| Guides index (EN / AR) | `/guides`, `/ar/guides` | BreadcrumbList, ItemList |
| Guides (3 English, 2 Arabic) | `/guides/...`, `/ar/guides/...` | Article, BreadcrumbList |
| Privacy, Terms | `/privacy`, `/terms` | — |

**Built in:**
- **Every page:** a unique title and description, one H1, a canonical URL, and English ↔ Arabic `hreflang` pairs with `x-default`.
- **Social previews:** Open Graph and Twitter cards with branded preview images (`/static/brand/og-en.png`, `og-ar.png`).
- **Crawl files:**
  - `/sitemap.xml` (with hreflang alternates)
  - `/robots.txt` (blocks private areas; allows Google, Bing and the AI search crawlers)
  - `/llms.txt`, a plain summary for AI assistants
  - `/site.webmanifest` and the favicon set
- **Private areas are never indexed:** `/app`, `/admin`, `/login`, `/register`, `/api` and the rest send `noindex` (both a meta tag and the `X-Robots-Tag` header). Missing pages return a real 404.
- **Speed:** gzip compression, long cache headers for static files, system fonts (nothing to download), and images with fixed sizes.
- **Mobile:** layouts are checked at phone width with no sideways scrolling, in both languages.
- **One canonical host:** `deploy/nginx.conf` sends `www.applyover.com` to `applyover.com` with a permanent (301) redirect.

**After launch:**
1. **Google Search Console:** add `applyover.com` and paste the verification code into `GOOGLE_SITE_VERIFICATION` in `.env`. Submit `https://applyover.com/sitemap.xml`.
2. **Bing Webmaster Tools:** do the same with `BING_SITE_VERIFICATION`. Bing also feeds several AI assistants.
3. **Social profiles:** create profiles (LinkedIn, X, Instagram) and list them in `SOCIAL_LINKS`; they're added to the structured data.
4. **Keep publishing guides:** add one or two a month in `app/content.py`. They appear in the sitemap and footer automatically. Good topics: CV examples by role, interview questions by role, country-specific job tips.
5. **Earn links:** guest posts, university career centres, LinkedIn articles and IT communities in the Gulf and Egypt linking to the guides.

## 7. Development
```bash
pip install -r requirements-dev.txt && python -m playwright install chromium
python run.py                      # http://localhost:8000
python cli.py create-admin you@example.com
python -m pytest -q                # 40 tests, including a real browser filling a form
```

## Files
```
app/main.py         pages, auth, user API, extension API, admin API
app/db.py           SQLite schema: users, sessions, consents, jobs (shared), matches, ads, notes, audit
app/pipeline.py     shared search → per-user matching → round-robin scoring
app/consent.py      consent wording (EN + AR)
app/insights.py     CV check score + market gap analysis (rule-based)
app/questionnaire.py  job-preferences questions, job families, salary conversion
app/analytics.py    internal aggregated analytics (small groups hidden)
app/leads.py        B2B outsourcing leads from public listings (scoring, talent fit, pitch)
app/plans.py        Free/Pro plans and limits
app/billing.py      payment providers (Paddle: checkout, signed webhooks, customer portal)
app/seo.py          head tags, JSON-LD, robots.txt, sitemap.xml, manifest
app/pages.py        server-rendered public pages (EN/AR landing, guides, pricing, 404)
app/content.py      marketing copy, FAQ and guides (English + Arabic)
app/skills.py       skill dictionary + extraction; app/learning.yaml = free learning links
app/security.py     password hashing, signed links, encryption
app/templates/      landing, auth, app (user), admin, legal
extension/          Chrome/Edge extension (manifest v3)
deploy/             install_vps.sh, systemd service, nginx, crontab
passenger_wsgi.py   cPanel / shared-hosting entry point
cli.py              cron tasks, create-admin, gen-keys, backup
```

## 6g. Public site design and home-page animation

- Public pages (`/`, `/ar`, guides, pricing, 404) use `app/static/site.css`; the dashboard keeps `style.css`.
- Fonts are self-hosted in `app/static/fonts/` (Bricolage Grotesque for headings, Readex Pro for body text in English and Arabic; both OFL, licenses included). No Google Fonts calls.
- The home-page "video" is a live HTML/CSS animation (`app/static/hero.js`), not a video file: CV read → matches → letter typed → form filled and stamped "Applied". It's ~6 KB, sharp on any screen, translated, and crawlable.
- Visitors can pause it, click a step to jump to it; it pauses when off-screen, and shows the final frame for people who set "reduce motion".
- Edit the demo text in `app/content.py` → `LANDING[lang]["demo"]`.

## 6h. Daily limits for free users (AI cost control)

Set per plan in `config.yaml` → `plans:`:
- `ai_calls_per_day` (free 8): all AI actions together (scores, letters, form answers, CV reading). After that, the free non-AI versions are used.
- `ai_letters_per_day` (free 3) on top of `ai_letters_per_month` (free 10).
- `ai_active_days` (free 3): the nightly AI scoring runs only for users who opened the app in the last 3 days. Others still get keyword scores; AI resumes the night after they come back.
Users who add their own AI key get Pro-level AI limits. Activity is tracked in `users.last_active` (written at most once an hour).

## 6i. Nightly batch scoring (Gemini Batch API, half price)

- `python cli.py score` (nightly, after `search`) gives every new match its free keyword score right away and sends the
  AI-eligible ones to Gemini as one batch. Users see "AI soon" on those jobs.
- `python cli.py collect` (every 20 min) picks up finished batches; AI scores, reasons and missing skills replace the
  keyword scores. Results usually arrive within minutes to a few hours (Google's target is 24 h).
- Batch calls still count toward each user's daily AI limits and the global daily cap.
- Instant scoring is kept for: "Find jobs now" in the dashboard, users with their own AI key, a non-Gemini shared key,
  or if submitting a batch fails (automatic fallback). Failed/expired batches keep the keyword scores; after
  `max_wait_hours` a stuck batch is cancelled.
- Settings: `config.yaml` → `ai_batch` (enabled, max_requests, max_wait_hours). Status: Admin → Overview.
- **Update your crontab** from `deploy/crontab.txt`: `score` once a night instead of every 15 minutes, plus `collect`.

## 6j. Demand check for a future "CV Review" community

The CV check page asks users once whether they'd use an anonymous CV Review community (Yes / Not for me; they can change
their answer). Admin → Overview shows the counts against the build targets in `config.yaml` → `cv_review_trigger`
(150 "yes" answers or 500 active users in 30 days). Admins see counts only, never who answered. Answers are included in
the user's data export and removed when they delete their account.
