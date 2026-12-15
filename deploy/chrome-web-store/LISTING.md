# Chrome Web Store / Edge Add-ons listing: ApplyOver

Upload `applyover-extension-<version>.zip` (built by `python cli.py build-extension`) in the
Chrome Web Store Developer Dashboard → Add new item. The same zip works for Microsoft Edge Add-ons (Partner Center).

## Store listing tab

**Name:** ApplyOver: AI job applications

**Summary (max 132 characters):**
Applies to the jobs you approve on ApplyOver: fills forms with your CV and a tailored cover letter. You stay in control.

**Category:** Productivity (Workflow & Planning) · **Language:** English (add Arabic later)

**Description:**
ApplyOver finds jobs that match your CV, writes a cover letter for each one, and applies for you, but only to the jobs you approve.

How it works
1. Create a free account at applyover.com and upload your CV.
2. Review your matches and approve the jobs you want.
3. The extension opens each approved application, fills it with your details, CV and cover letter, and submits it on
   supported career sites (Greenhouse, Lever, Ashby, Workable).
4. On LinkedIn Easy Apply it fills every step and leaves the final "Submit" click to you.
5. Anything it can't finish safely (a CAPTCHA, a sign-in, an unusual question) moves to "Needs you" in your dashboard.

You stay in control
• Nothing is sent without your approval, and there's a daily limit so you never spam employers.
• Turn automatic applying off at any time from the extension.
• It never asks for your job-site passwords. You sign in to sites yourself.
• Cover letters use only facts from your CV. Nothing is invented.

Also included
• "Fill this page": fill any application form you're on with your saved details.
• "Save this job": add any job page to your ApplyOver dashboard with a tailored cover letter.

Free to use. Made by Barmageyat. Privacy policy: https://applyover.com/privacy

**Screenshots (1280×800):** `screenshot-1.png`, `screenshot-2.png`, `screenshot-3.png` in this folder.
**Small promo tile (440×280):** `promo-440x280.png`. **Icon:** `extension/icons/128.png`.
**Official URL / homepage:** https://applyover.com · **Support:** your support email.

## Privacy tab

**Single purpose:**
Fill and submit job applications that the user has approved in their ApplyOver account, and save job pages to that account.

**Permission justifications:**
- `storage`: keeps the user's connection code and the "apply automatically" setting.
- `alarms`: checks every minute for newly approved applications while the browser is open.
- `tabs`: opens each approved job's application page in a new tab and closes it when done.
- `scripting`: fills the application form on the job page the extension opened (or the page the user chooses with "Fill this page").
- `activeTab`: "Fill this page" and "Save this job" act on the tab the user is on when they click.
- Host permission `<all_urls>`: employers host application forms on thousands of different career sites and their own
  domains, so the extension must be able to fill a form on whatever site a job's "Apply" link points to. It only acts
  on pages it opened for an approved application, or the page the user explicitly asks it to fill or save.

**Remote code:** No, I am not using remote code. (All JavaScript is in the package; the server only sends data.)

**Data usage (tick these):**
- Personally identifiable information (name, email, phone, used to fill forms)
- Authentication information (the ApplyOver connection code only)
- Website content (the job page's title and text, when the user saves a job; form screenshots when a step fails)

**Certify all three:** not sold to third parties; not used for purposes unrelated to the single purpose; not used for
creditworthiness or lending.

**Privacy policy URL:** https://applyover.com/privacy#extension

## Distribution tab
Free · Public · All regions (or start with "Unlisted" to test with a few users).

## After it's approved
1. Copy the store URL and the extension ID (the last part of the URL).
2. Put them in `config.yaml` → `extension:` (`chrome_store_url`, `ids`), and the Edge URL/ID once that's approved.
3. `git pull` on the server and restart. The dashboard then shows "Add to Chrome" and a one-click "Connect" button.

Updating: bump `version` in `extension/manifest.json`, run `python cli.py build-extension`, upload the new zip.
