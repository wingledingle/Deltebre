/*
 * Profile schema and field-matching rules.
 *
 * Design rule: a rule should only match when we are confident. Label rules are
 * anchored (they must match the WHOLE normalized label) so that "Company name"
 * never matches "name" and "Emergency contact phone" never matches "phone".
 * Loaded both in the options page and in the page (content script).
 */
(function (root) {
  'use strict';

  // ---------- normalization ----------

  function norm(s) {
    return String(s || '')
      .normalize('NFKD').replace(/[̀-ͯ]/g, '')
      .replace(/([a-z])([A-Z])/g, '$1 $2')
      .toLowerCase()
      .replace(/\(\s*(required|optional)\s*\)/g, ' ')
      .replace(/\b(required|optional)\s*$/g, ' ')
      .replace(/[*✱∗⁎＊✲✳†]/g, ' ')
      .replace(/[^a-z0-9]+/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
  }

  /** Normalized label with any parenthetical removed: "First name (as on passport)" -> "first name". */
  function normCore(s) {
    return norm(String(s || '').replace(/\([^)]*\)/g, ' ').replace(/\[[^\]]*\]/g, ' '));
  }

  function digits(s) { return String(s || '').replace(/\D/g, ''); }

  // ---------- profile schema ----------
  // kind: 'text' | 'yesno' | 'file'
  // ac: HTML autocomplete tokens (strongest signal)
  // label: anchored regexes against the core-normalized label
  // attr: anchored regexes against normalized name / id / data-automation-id segments
  // question: unanchored regexes for long yes/no questions (with `not` exclusions)
  // multi: allow filling more than one field with this value (e.g. "confirm email")

  const FIELDS = [
    { key: 'firstName', title: 'First name', group: 'Name', kind: 'text',
      ac: ['given-name'],
      label: [/^(legal )?first( legal)?( name)?$/, /^given names?( s)?$/, /^forename$/, /^first name legal$/],
      attr: [/^(legal )?first ?name$/, /^fname$/, /^given ?name$/] },
    { key: 'lastName', title: 'Last name', group: 'Name', kind: 'text',
      ac: ['family-name'],
      label: [/^(legal )?last( legal)?( name)?$/, /^surname$/, /^family name$/, /^last name legal$/],
      attr: [/^(legal )?last ?name$/, /^lname$/, /^surname$/, /^family ?name$/] },
    { key: 'fullName', title: 'Full name', group: 'Name', kind: 'text',
      ac: ['name'],
      label: [/^(your )?(full )?(legal )?name$/, /^full legal name$/, /^name surname$/, /^first and last name$/],
      attr: [/^full ?name$/, /^candidate name$/, /^applicant name$/] },
    { key: 'preferredName', title: 'Preferred name', group: 'Name', kind: 'text', optional: true,
      ac: ['nickname'],
      label: [/^preferred (first )?name$/, /^nickname$/, /^name you go by$/],
      attr: [/^preferred (first )?name$/, /^nickname$/] },

    { key: 'email', title: 'Email', group: 'Contact', kind: 'text', multi: true,
      ac: ['email'],
      label: [/^(your )?e ?mail( address)?$/, /^(confirm|re enter|reenter|verify|repeat) (your )?e ?mail( address)?$/],
      attr: [/^e ?mail( address)?$/, /^(confirm )?e ?mail$/] },
    { key: 'phone', title: 'Phone', group: 'Contact', kind: 'text',
      ac: ['tel', 'tel-national'],
      label: [/^(your )?(phone|telephone|mobile|cell)( phone)?( number| no)?$/, /^contact (phone )?number$/, /^phone mobile$/, /^mobile phone number$/],
      attr: [/^(phone|telephone|mobile|cell)( phone)?( number)?$/, /^tel$/] },

    { key: 'addressLine1', title: 'Street address', group: 'Address', kind: 'text', optional: true,
      ac: ['address-line1', 'street-address'],
      label: [/^(street )?address( line)?( 1)?$/, /^street( address)?$/, /^address 1$/],
      attr: [/^address ?(line ?)?1$/, /^street( address)?$/] },
    { key: 'city', title: 'City', group: 'Address', kind: 'text',
      ac: ['address-level2'],
      label: [/^(city|town|city town|town city)$/, /^city of residence$/],
      attr: [/^city$/] },
    { key: 'state', title: 'State / province', group: 'Address', kind: 'text',
      ac: ['address-level1'],
      label: [/^(state|province|state province|province state|state region|region)$/],
      attr: [/^(state|province|region)$/] },
    { key: 'postalCode', title: 'ZIP / postal code', group: 'Address', kind: 'text',
      ac: ['postal-code'],
      label: [/^(zip|zip code|zipcode|postal code|postcode|zip postal code|postal zip code)$/],
      attr: [/^(zip|zip ?code|postal ?code|post ?code)$/] },
    { key: 'country', title: 'Country', group: 'Address', kind: 'text', multi: true,
      ac: ['country-name', 'country'],
      label: [/^country( region)?$/, /^(current )?country of residence$/, /^country region of residence$/, /^what is your (current )?country of residence$/,
        /^(please )?(choose|select) the country (in which|where) you (are|currently) (currently )?(located|based|live|reside)$/, /^country you (live|reside) in$/,
        /^(what|which) country (are you|do you) (currently )?(based|located|live|reside)( in)?$/, /^country (you are )?(currently )?based in$/],
      attr: [/^country( region)?$/] },
    { key: 'location', title: 'Location (e.g. "Austin, TX")', group: 'Address', kind: 'text', optional: true,
      label: [/^(current )?location$/, /^location city$/, /^where are you (currently )?(located|based)$/],
      attr: [/^(current )?location$/] },

    { key: 'linkedin', title: 'LinkedIn URL', group: 'Links', kind: 'text',
      label: [/^linked ?in( profile)?( url| link)?$/, /^linked ?in profile url$/],
      attr: [/^linked ?in( profile)?( url)?$/, /^urls linked ?in$/] },
    { key: 'github', title: 'GitHub URL', group: 'Links', kind: 'text', optional: true,
      label: [/^git ?hub( profile)?( url| link)?$/],
      attr: [/^git ?hub( profile)?( url)?$/, /^urls git ?hub$/] },
    { key: 'website', title: 'Website / portfolio', group: 'Links', kind: 'text', optional: true,
      label: [/^(personal )?(website|site|web site)( url)?$/, /^portfolio( website| url| link)?$/, /^website portfolio$/, /^portfolio website$/],
      attr: [/^(personal )?website( url)?$/, /^portfolio( url)?$/, /^urls portfolio$/] },

    { key: 'currentCompany', title: 'Current company', group: 'Work', kind: 'text', optional: true,
      label: [/^current (company|employer)( name)?$/, /^(current or )?most recent (company|employer)$/],
      attr: [/^current (company|employer)$/] },
    { key: 'currentTitle', title: 'Current job title', group: 'Work', kind: 'text', optional: true,
      label: [/^current (job )?(title|position|role)$/, /^(current or )?most recent (job )?title$/],
      attr: [/^current (job )?title$/] },
    { key: 'salary', title: 'Salary expectation', group: 'Work', kind: 'text', optional: true,
      label: [/^(desired|expected) (salary|compensation)$/, /^salary expectations?$/, /^compensation expectations?$/],
      attr: [/^(desired|expected) salary$/, /^salary expectations?$/] },
    { key: 'noticePeriod', title: 'Notice period / start date', group: 'Work', kind: 'text', optional: true,
      label: [/^notice period$/, /^(earliest|available|desired) start date$/, /^when can you start$/],
      attr: [/^notice period$/] },

    { key: 'school', title: 'School (most recent)', group: 'Education', kind: 'text', optional: true,
      label: [/^(school|university|college|institution)( name)?$/, /^school university$/],
      attr: [/^(school|university|institution)( name)?$/] },
    { key: 'degree', title: 'Degree', group: 'Education', kind: 'text', optional: true, choices: "High school,Associate's,Bachelor's,Master's,MBA,PhD,MD,JD,Engineer's",
      label: [/^degree( type)?$/], attr: [/^degree$/] },
    { key: 'major', title: 'Major / field of study', group: 'Education', kind: 'text', optional: true,
      label: [/^(major|field of study|area of study|discipline|concentration)$/],
      attr: [/^(major|field of study|discipline)$/] },

    { key: 'workAuthorized', title: 'Legally authorized to work?', group: 'Eligibility', kind: 'yesno',
      question: [/\b(legally )?(authori[sz]ed|eligible|permitted|entitled|right) to work\b/],
      not: [/sponsor/, /\bvisa status\b/] },
    { key: 'needsSponsorship', title: 'Will you require visa sponsorship?', group: 'Eligibility', kind: 'yesno',
      question: [/\bsponsorship\b/, /\bsponsor\b/],
      not: [/\bsponsorship program\b/] },
    { key: 'over18', title: 'At least 18 years old?', group: 'Eligibility', kind: 'yesno',
      question: [/\b(at least|over|older than) 18\b/, /\b18 years (of age )?or older\b/, /\b18 or older\b/] },
    { key: 'willingToRelocate', title: 'Willing to relocate?', group: 'Eligibility', kind: 'yesno', optional: true,
      question: [/\b(willing|open|able) to relocate\b/],
      // "Are you based in X or willing to relocate?" also depends on where you live: not answerable from this alone.
      not: [/assistance/, /package/, /\b(based|located|live|living|reside|residing)\b/] },

    { key: 'resume', title: 'Resume file', group: 'Files', kind: 'file' },
  ];

  /** Fields inside a repeating education or work-history entry ("School", "Company name", ...). */
  const ENTRY_FIELDS = {
    edu: {
      school: [/^(school|university|college|institution)( name)?$/, /^school university$/],
      degree: [/^degree( type| level)?$/],
      major: [/^(major|field of study|area of study|discipline|concentration|subject)$/],
      startYear: [/^start (date )?year$/, /^from year$/],
      endYear: [/^(end|graduation|completion) (date )?year$/, /^to year$/, /^year (of graduation|graduated)$/],
    },
    job: {
      company: [/^(company|employer|organization|organisation)( name)?$/],
      title: [/^(job )?title$/, /^(position|role)( title)?$/],
      location: [/^(job |work )?location$/],
      startYear: [/^start (date )?year$/, /^from year$/],
      endYear: [/^end (date )?year$/, /^to year$/],
    },
  };
  const SECTION_HINT = {
    edu: /\b(educat\w*|school|academic|degree)\b/,
    job: /\b(employ\w*|experience|work history|positions?|jobs?)\b/,
  };

  /** Questions we never answer automatically, even if a value could be guessed. */
  const NEVER_FILL = [
    /\bgender\b/, /\bsex\b/, /\brace\b/, /\bethnic/, /\bhispanic\b/, /\blatin[oxa]\b/, /\bveteran\b/,
    /\bdisabilit/, /\bsexual orientation\b/, /\btransgender\b/, /\bpronouns?\b/, /\bdate of birth\b/, /\bbirth ?date\b/,
    /\bsocial security\b/, /\bssn\b/, /\bnational (id|insurance)\b/, /\bpassport number\b/,
    /\bcriminal\b/, /\bconvicted\b/, /\bfelony\b/, /\bpassword\b/, /\bsignature\b/,
  ];

  /** Section headings that mean "these fields are about someone else". */
  const OTHER_PERSON_CONTEXT = /\b(reference|references|referee|emergency|next of kin|referr(al|er|ed)|referring|spouse|guardian|parent|work history|employment history|work experience|employment experience|previous employ\w*|past employ\w*|employer|employers)\b/;

  const PERSONAL_KEYS = new Set(['firstName', 'lastName', 'fullName', 'preferredName', 'email', 'phone',
    'addressLine1', 'city', 'state', 'postalCode', 'country', 'location', 'linkedin', 'github', 'website']);

  // ---------- geography (for dropdowns & the country check on eligibility questions) ----------

  const COUNTRY_ALIASES = [
    ['united states', 'united states of america', 'usa', 'us', 'u s', 'u s a', 'america'],
    ['united kingdom', 'uk', 'u k', 'great britain', 'britain', 'gb', 'england', 'scotland', 'wales', 'northern ireland'],
    ['canada', 'ca'], ['australia', 'au'], ['new zealand', 'nz'], ['ireland', 'republic of ireland', 'ie'],
    ['germany', 'deutschland', 'de'], ['france', 'fr'], ['spain', 'espana', 'es'], ['italy', 'it'],
    ['netherlands', 'the netherlands', 'holland', 'nl'], ['belgium'], ['switzerland'], ['austria'], ['sweden'],
    ['norway'], ['denmark'], ['finland'], ['poland'], ['portugal'], ['czech republic', 'czechia'], ['romania'],
    ['greece'], ['hungary'], ['india', 'in'], ['china'], ['japan'], ['south korea', 'korea republic of', 'republic of korea', 'korea'],
    ['singapore', 'sg'], ['hong kong'], ['taiwan'], ['philippines'], ['vietnam', 'viet nam'], ['indonesia'],
    ['malaysia'], ['thailand'], ['pakistan'], ['bangladesh'], ['israel'], ['united arab emirates', 'uae'],
    ['saudi arabia'], ['turkey', 'turkiye'], ['egypt'], ['nigeria'], ['kenya'], ['south africa'],
    ['mexico', 'mx'], ['brazil', 'brasil'], ['argentina'], ['chile'], ['colombia'], ['peru'], ['ukraine'], ['russia', 'russian federation'],
  ];
  const US_STATES = {
    AL: 'Alabama', AK: 'Alaska', AZ: 'Arizona', AR: 'Arkansas', CA: 'California', CO: 'Colorado', CT: 'Connecticut',
    DE: 'Delaware', DC: 'District of Columbia', FL: 'Florida', GA: 'Georgia', HI: 'Hawaii', ID: 'Idaho', IL: 'Illinois',
    IN: 'Indiana', IA: 'Iowa', KS: 'Kansas', KY: 'Kentucky', LA: 'Louisiana', ME: 'Maine', MD: 'Maryland',
    MA: 'Massachusetts', MI: 'Michigan', MN: 'Minnesota', MS: 'Mississippi', MO: 'Missouri', MT: 'Montana',
    NE: 'Nebraska', NV: 'Nevada', NH: 'New Hampshire', NJ: 'New Jersey', NM: 'New Mexico', NY: 'New York',
    NC: 'North Carolina', ND: 'North Dakota', OH: 'Ohio', OK: 'Oklahoma', OR: 'Oregon', PA: 'Pennsylvania',
    RI: 'Rhode Island', SC: 'South Carolina', SD: 'South Dakota', TN: 'Tennessee', TX: 'Texas', UT: 'Utah',
    VT: 'Vermont', VA: 'Virginia', WA: 'Washington', WV: 'West Virginia', WI: 'Wisconsin', WY: 'Wyoming',
    PR: 'Puerto Rico',
    AB: 'Alberta', BC: 'British Columbia', MB: 'Manitoba', NB: 'New Brunswick', NL: 'Newfoundland and Labrador',
    NS: 'Nova Scotia', ON: 'Ontario', PE: 'Prince Edward Island', QC: 'Quebec', SK: 'Saskatchewan',
  };

  /** All normalized spellings that mean the same thing as `value` for the given key. */
  // Degree levels, as offered on the profile page, and the ways application forms spell them.
  const DEGREES = {
    "High school": ['high school', 'high school diploma', 'secondary school', 'ged', 'high school or equivalent'],
    "Associate's": ['associate s', 'associates', 'associate', 'associate s degree', 'associates degree', 'associate degree', 'aa', 'as', 'a a', 'a s'],
    "Bachelor's": ['bachelor s', 'bachelors', 'bachelor', 'bachelor s degree', 'bachelors degree', 'bachelor degree', 'ba', 'bs', 'bsc', 'b a', 'b s', 'b sc', 'bachelor of arts', 'bachelor of science', 'undergraduate degree'],
    "Master's": ['master s', 'masters', 'master', 'master s degree', 'masters degree', 'master degree', 'ms', 'msc', 'ma', 'm s', 'm a', 'm sc', 'master of science', 'master of arts'],
    'MBA': ['mba', 'm b a', 'master of business administration', 'master of business administration m b a'],
    'PhD': ['phd', 'ph d', 'doctorate', 'doctoral degree', 'doctor of philosophy', 'doctor of philosophy ph d'],
    'MD': ['md', 'm d', 'doctor of medicine', 'doctor of medicine m d'],
    'JD': ['jd', 'j d', 'juris doctor', 'juris doctor j d'],
    "Engineer's": ['engineer s degree', 'engineers degree', 'engineer s'],
  };

  function aliasesFor(key, value) {
    const v = norm(value);
    if (!v) return [];
    const out = new Set([v]);
    if (key === 'degree') {
      for (const [name, list] of Object.entries(DEGREES)) {
        if (norm(name) === v || list.includes(v)) { out.add(norm(name)); list.forEach((x) => out.add(x)); }
      }
    }
    if (key === 'country') {
      for (const group of COUNTRY_ALIASES) if (group.includes(v)) group.forEach((g) => out.add(g));
    }
    if (key === 'state') {
      for (const [abbr, name] of Object.entries(US_STATES)) {
        if (v === abbr.toLowerCase() || v === norm(name)) { out.add(abbr.toLowerCase()); out.add(norm(name)); }
      }
    }
    return [...out];
  }

  /** Every country mentioned in a (normalized) question, as canonical names. */
  function countriesMentioned(normText) {
    const t = ' ' + normText + ' ';
    const found = new Set();
    for (const group of COUNTRY_ALIASES) {
      for (const alias of group) {
        // Two-letter aliases ("us", "in", "it") are English words; only accept the unambiguous ones.
        if (alias.length <= 2 && !['us', 'uk', 'u s', 'u k'].includes(alias)) continue;
        if (alias === 'us' && !/\b(in|the) us\b/.test(normText)) continue; // "us" alone is a pronoun
        if (t.includes(' ' + alias + ' ')) { found.add(group[0]); break; }
      }
    }
    return [...found];
  }

  function canonicalCountry(value) {
    const v = norm(value);
    for (const group of COUNTRY_ALIASES) if (group.includes(v)) return group[0];
    return v;
  }

  const api = {
    FIELDS, NEVER_FILL, OTHER_PERSON_CONTEXT, ENTRY_FIELDS, SECTION_HINT, DEGREES, PERSONAL_KEYS, US_STATES, COUNTRY_ALIASES,
    norm, normCore, digits, aliasesFor, countriesMentioned, canonicalCountry,
    byKey: Object.fromEntries(FIELDS.map((f) => [f.key, f])),
  };
  root.JobFillFields = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : self);
