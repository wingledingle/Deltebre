# Job Application Autofill (Chromium extension)

Fills job application forms from your saved profile, built so that what it fills is right.

## Install (Chrome, Edge, Brave, Arc, any Chromium browser)

1. Download this repo (or `git clone` it).
2. Open `chrome://extensions` and switch on **Developer mode** (top right).
3. Click **Load unpacked** and choose the `extension/` folder.
4. The profile page opens. Choose your resume (**PDF or Word .docx**). It's read locally in your browser
   (nothing is uploaded) and fills in your name, email, phone, address, LinkedIn, GitHub and website,
   including links hidden behind words like "LinkedIn". Imported values are **highlighted orange**: check
   each one, add what a resume doesn't say (work authorization, etc.), then **Save**. The same file is
   attached to applications for you.

To fill an application, open it and click the toolbar icon, then **Fill this page**. You can also press
**Alt+Shift+F**.

## How it keeps fills correct

A tool that guesses will put your phone number in the "Emergency contact" box sooner or later. This one
only fills a field when it's sure, and **reports everything else to you** in a panel on the page:

| Panel group | Meaning |
|---|---|
| 🟢 **Filled & verified** | Filled, then read back after the page re-rendered, and the value is what was intended. |
| 🟠 **Needs your attention** | Required fields it couldn't fill, unclear labels, values the page rejected or reformatted wrongly, dropdowns with no exact matching option. |
| ⚪ **Left unchanged / left for you** | Fields that already had a value, and sensitive questions it never answers. |

The rules it follows:

- **It never submits** and never clicks buttons.
- **It never overwrites** anything already filled in.
- **It fills only on a confident match.** Labels must match as a whole ("Company name" is never read
  as "name"). A visible label beats hidden developer ids. If two signals disagree, it asks you.
- **It never answers EEO or sensitive questions:** gender, race, veteran status, disability, DOB, SSN,
  passwords, signatures.
- **It skips fields about other people:** sections for references, emergency contacts, referrals
  and past employers.
- **It picks dropdown and Yes/No options only on an exact match.** "United States (+1)" in a phone-code
  list isn't picked, and when two options both start with "Yes" (like "Yes, now" and "Yes, in the
  future") it asks you.
- **Eligibility answers are country-aware.** "Authorized to work in Germany?" isn't answered unless
  Germany is in your profile's country list.
- **Location search boxes** (Greenhouse, Lever, Ashby): it types your city and picks the one suggestion
  whose city, state *and* country match your profile, so it never picks Austin, Minnesota. If none match,
  or several do, it clears what it typed and flags the field.
- **Values that are too long** for a box's character limit are flagged, not cut short.
- **One field per profile value.** If a second "Phone" box shows up, it's flagged, not filled again.
  The exception is "Confirm email".
- **Undo** clears everything it filled.

## Education & work history

Add your schools and jobs on the profile page (most recent first). On forms with education or employment
sections, the 1st block gets your 1st entry, the 2nd block your 2nd, and so on. If you have more entries than
blocks, it clicks the form's **Add another** button.

- **Degree** is picked from a list on your profile ("Bachelor's", "Master's"…), so it can be matched to each
  form's wording ("Bachelor's Degree", "B.S.", …).
- **School**: it searches the form's list and accepts only the one entry that is the same school.
  "University of Texas at Austin" matches "University of Texas - Austin", but "University of London"
  doesn't match "Goldsmiths, University of London", so you'd be asked to choose.
- Verified live on Discord's Greenhouse form (school, degree, discipline, two education blocks). Employment
  sections are tested on a copy of Greenhouse's layout only. Live Greenhouse forms with employment sections
  (Coinbase, Dropbox) block automated browsers, so they couldn't be checked.

## Saved answers (answer once, reuse everywhere)

Questions your profile doesn't cover ("Have you worked here before?", "How did you hear about us?", notice
period...) are flagged the first time. Answer them on the page, then click **Remember my answers** in the
panel. The next form that asks the same question gets the same answer, labelled *From your saved answers*.

- The company's name is swapped for a placeholder, so "Have you worked at **GitLab**?" also matches
  "Have you worked at **Figma**?".
- Written answers to company-specific questions ("Why do you want to join GitLab?") are never saved or reused.
- Sensitive questions (EEO, disability...) are never saved.
- A saved dropdown answer is used only if the exact same option exists. Otherwise the question is flagged.
- See, edit or delete saved answers on the profile page. They're included in **Export profile**.

## What it does *not* do (yet)

- **Work history on Workday, Taleo and SuccessFactors.** These need an account per company, so they
  haven't been tested live. Education and work-history sections on Greenhouse-style forms are supported
  (see below).
- **Custom dropdowns** built from `<div>`s (react-select, Workday's prompt widgets). Only native
  `<select>` and radio buttons are chosen automatically. Custom ones are flagged.
- **Free-text questions** ("Why do you want to work here?").
- **Scanned (image-only) PDFs** have no text to read. You'll get a clear message. Export the resume
  from Word or Google Docs as a PDF instead. Old `.doc` files can still be uploaded to applications but
  not read. Save as `.docx` or PDF to import.

## Permissions

- `activeTab` + `scripting`: run only on the tab you clicked, only when you click.
- `storage`: your profile and resume are kept locally in the browser. Nothing is sent anywhere.
- Optional "all sites" access: only if you click **Allow on embedded forms**. Some companies embed the
  application from another site in an iframe, and Chrome requires this for the extension to reach it.

## Development

```bash
npm install
npm test        # ATS-style forms, React forms, traps, PDF/Word resume import, and the real extension in Chromium
```

- `extension/lib/fields.js`: profile schema and matching rules (the place to add a field)
- `extension/content/filler.js`: in-page matching, filling, verification and the review panel
- `extension/lib/extract.js`: reads text and links out of PDF (bundled pdf.js) and .docx files
- `extension/lib/importer.js`: resume text / JSON Resume to profile suggestions
- `extension/vendor/`: pdf.js 4.10.38 (Apache-2.0). Extensions can't load code from the web, so it ships inside.
- `tests/fixtures/`: Greenhouse-, Lever- and Workday-style forms, a React form, and `traps.html`
  (fields that must **not** be filled)
