# Backlog status

What this first build covers against the development backlog (Version 2). The backlog describes about
10 two-week sprints; this build covers every MVP story that does not wait on client inputs (V15 workbook, CBA rules, C03), plus most P2 stories, as a working,
tested, deployable application. Items marked Partial or Not started are listed so they can be planned.

Legend: ✅ done · 🟡 partial (see note) · ⬜ not started

## Beyond the backlog: Triple I design and first-time user experience
| Item | Status | Note |
|---|---|---|
| Triple I branding | ✅ | Logo mark as SVG, Triple I green, Archivo (self-hosted, OFL), favicon, branded sign-in, guide and deploy guide |
| A-to-Z journey | ✅ | Shared journey content (`web/public/journey.js`) drives the app and the guide map: 5 phases, 14 steps |
| Journey bar and step cards | ✅ | Every step page shows where you are, what the step is, why, what you need, what to do and when you are done; previous/next and "send to review" at the bottom |
| Dashboard next step and journey map | ✅ | "Your next step" card and a five-lane journey map with status and actions |
| Info points | ✅ | Click-to-open explanations (ⓘ) on key fields and numbers, from one shared glossary |
| First-time tour and "Start here" | ✅ | Five-slide tour after the first sign-in (reopen from the menu); start-here cards on the home page |
| Guide ↔ app links | ✅ | Guide steps open the same step in the app (`/go/step/N`); every step card links back to the map |

## Epic 0: Platform and Railway deployment
| Story | Status | Note |
|---|---|---|
| 0.1 Repository and CI | ✅ | `web/ api/ worker/ engine/ library/ tests/ docs/`; GitHub Actions: ruff, mypy (engine), tsc, tests, migration up/down/check, pip-audit, npm audit; pre-commit config |
| 0.2 Railway environments | 🟡 | One root image for every service; the service name (or `EMT_ROLE`) picks api, web, worker or nightly. The API runs migrations and the seed at start; the web service forwards `/api` to the API (no CORS setup). api and web are running on Railway. Staging and production setup is written step by step in the deploy guide (step 7); creating the production environment is a few clicks in Railway, still to do |
| 0.3 File storage | ✅ | S3/R2 with per-tenant prefixes, signed download URLs and (with `S3_DIRECT_UPLOAD`) signed upload URLs straight to the bucket; SHA-256 recorded on completion; nightly warns if versioning is off or public access is open; Postgres fallback when no bucket |
| 0.4 Backups and restore | 🟡 | Nightly pg_dump to bucket with 35-day retention; `RESTORE_CHECK=true` restores each dump into a scratch database and compares audit-event counts (tested locally). Running it on Railway staging is still to do |
| 0.5 Monitoring and errors | 🟡 | JSON logs with request_id and user_id; Sentry wired into api, worker and nightly (switched on by `SENTRY_DSN`, no personal data sent). Needs the Sentry account and DSN to go live |
| 0.6 Security baseline | ✅ | JWT secret from `JWT_SECRET` or generated once and stored; HTTPS (Railway); short-lived JWT + refresh; lockout after 5 failures; rate limit on sign-in, forgot and reset (10/min, shared through Redis when set); same-origin API; vulnerability scans in CI; secrets in variables |

## Epic 1: Identity, tenancy and permissions
| Story | Status | Note |
|---|---|---|
| 1.1 Login | ✅ | Email/password, lockout, rate limit; two-factor required for Admin and Lead reviewer (guided setup with QR code; `ENFORCE_2FA=false` only for tests); password reset by email link that works once and expires in 60 minutes (needs SMTP settings, otherwise reset by an Admin) |
| 1.2 Banks as tenants | ✅ | tenant_id on records, enforced on every engagement query; test proves bank A cannot read bank B |
| 1.3 Roles | ✅ | Matrix 0.4 enforced in the API; 403 logged as an audit event; role changes need a reason |
| 1.4 Engagement membership | ✅ | Consultants/leads see only engagements they are members of |
| 1.5 Session and access review | ✅ | Access review page and CSV, sign out everywhere, deactivate with reason |

## Epic 2: Audit and traceability core
| Story | Status | Note |
|---|---|---|
| 2.1 Append-only audit log | ✅ | All listed fields; DB trigger rejects UPDATE/DELETE/TRUNCATE (tested) |
| 2.2 Automatic capture | ✅ | SQLAlchemy before_flush hook: one event per changed field; jobs log as the user who started them |
| 2.3 Hash chain | ✅ | prev_hash + SHA-256; `/audit/verify`; nightly verification |
| 2.4 Mandatory reasons | ✅ | Configurable per model (`__reason_fields__`); 422 without reason; UI reason dialog. A first entry into an empty field does not need a reason; any change of an existing value does |
| 2.5 Object history | ✅ | History tab on documents, topics, candidates, scoring rows; filter by field |
| 2.6 Audit log screen and export | ✅ | Filters + CSV export (export itself audited). Excel export of the log not yet |
| 2.7 Engine run snapshots | ✅ | Full input JSON, results, checks, library/engine version, hashes; "Re-run snapshot" proves identical results |
| 2.8 Lineage | ✅ | Score → L, M, each factor with who/when/reason, weights, citations (document version or loan-book cell, page, hash); counts → rows; every export in the register links to its run's lineage |
| 2.9 Compare runs | ✅ | Results → Compare runs: changed inputs with the reasons from the audit log |
| 2.10 Sensitive views log | 🟡 | Loan book views and all downloads logged |

## Epic 3: Library
| Story | Status | Note |
|---|---|---|
| 3.1 Library versions | ✅ | Draft → Published → Retired; published read-only; engagements pinned; change notes required |
| 3.2 Requirements register | 🟡 | Model, counts by standard, list screen; only 10 illustrative rows; V15 import and CRUD screens pending |
| 3.3 Topic universe | 🟡 | 38 illustrative topics with Enabler/Core presets; real 75 topics to import |
| 3.4 CBA and Armenian rules | ⬜ | |
| 3.5 Method parameters | ✅ | Weights, thresholds, anchors, PBT anchors, grouping rules; sum-to-100% validation; change only via new version. Values are placeholders until V15 sheet 7 is loaded |
| 3.6 Grouping rules | ✅ | R1–R6 as reason codes (descriptions are placeholders) |
| 3.7 Question bank (204) | ⬜ | Depends on gap analysis C03 |
| 3.8 NACE → CBA ESG map | 🟡 | Loan book accepts a CBA ESG score column; the mapping table needs the CBA source |
| 3.9 Climate hazard data | ⬜ | P2 |
| 3.10 Peer library | ✅ | Peers, report year, method note, topic scores 0/1/2 with citation and page (5 illustrative peers) |
| 3.11 Library diff | ✅ | Library → Compare versions |

## Epic 4: Engagement setup
| Story | Status | Note |
|---|---|---|
| 4.1 Create an engagement | ✅ | Statuses Setup → … → Locked; steps 0–13 created |
| 4.2 Bank profile | ✅ | Figures with source; PBT-based AMD anchors shown on scoring |
| 4.3 Time horizons | ✅ | Defaults ≤1 / 1–5 / >5 with planning links; reason + warning after scoring started |
| 4.4 Step workflow | ✅ | Draft → In review → Approved; approved records read-only (enforced server-side); reopen needs reason and is audited (email notification needs the email provider) |
| 4.5 Dashboard | ✅ | Steps, open requests, check errors, last run, rating counts, funnel |

## Epic 5: Documents
| Story | Status | Note |
|---|---|---|
| 5.1 Unified register | ✅ | Statuses, readability, priority, owner, dates; saved views; times cited |
| 5.2 Standard request list | ✅ | Loaded from the library at setup |
| 5.3 Request export | ✅ | Excel, sorted by priority |
| 5.4 Upload with versions | ✅ | Versions with SHA-256, uploader, size; ClamAV virus scan (clean / infected / not scanned); infected files cannot be downloaded or cited; rescan button |
| 5.5 Bank portal | ✅ | Bank coordinators see their bank, upload, mark Not available with comment; the engagement team gets an email when the bank uploads (with SMTP settings) |
| 5.6 Citations | ✅ | Picker (document version + page + quote), no free text, "newer version available" flag |
| 5.7 Provisional flag | ✅ | Rows linked to open requests show as provisional |
| 5.8 Reminders | ✅ | Nightly email for overdue requests (at most weekly), plus a button on Documents |

## Epic 6: Portfolio analytics
| Story | Status | Note |
|---|---|---|
| 6.1 Upload and mapping | ✅ | CSV/XLSX, mapping saved per bank, immutable dataset versions (hash, rows, total, mapping) |
| 6.2 Cleaning rules | ✅ | Sign reversal, matured residuals, duplicates, missing NACE/location, before/after per exception |
| 6.3 Sector and ESG tables | ✅ | Sector, CBA ESG score, segment, unclassified share with >5% warning |
| 6.4 Geography | 🟡 | Region table; hazard overlay P2 |
| 6.5 Funding allocation | ✅ | Funding sources registered (by hand, by Excel, or read from the loan book's funding column), tagged Green / MSME / Other, each allocated to one opportunity row; re-allocation needs a reason; Q12 |
| 6.6 Maturity buckets | ✅ | By engagement horizons |
| 6.7 Reconciliation | ✅ | Tolerance, explanation required before step 2 approval (Q09) |
| 6.8 Concentration | ✅ | Top-10 / top-20 |
| 6.9 Use as evidence | ✅ | Any citation can point to a loan-book table cell (table, cell, value and dataset hash) |
| 6.10–6.11 GHG calculators | ⬜ | P3 |

## Epics 7–11: Value chain, layers, grouping, scoring, engine
| Story | Status | Note |
|---|---|---|
| 7.1 Value-chain map | ✅ | 29 working nodes in three stages (the V15 template replaces them on import); facts and citations per node; topics passing Layer 1 counted per node; node picker on topics |
| 7.2 Layer 1 | ✅ | Results, nodes, channels, horizon, rationale; presets locked; Filter out needs rationale |
| 8.1 Signal scoring | ✅ | S1–S5 with rubric text, strength rule, citation required above 0 |
| 8.2 Critical rule | ✅ | Lifts a chosen signal 0 → 1, reason required, badged |
| 8.3 Verdict | ✅ | Suggestion from strength; different verdict needs a reason |
| 8.4 Evidence gaps | ✅ | Per topic: gap note, link an existing request or create a new one; "Evidence gaps by topic" view on Documents |
| 9.1 Peer selection | ✅ | 4–6 peers, reason per peer, audited |
| 9.2 Layer 3 outcome | ✅ | Counts, outcome, final role, override with reason code + text, "Layer 3 in numbers". The outcome rule set is an interpretation (see `emt_engine/layers.py`); confirm against V15 |
| 9.3 Peer evidence view | ✅ | |
| 10.1 Candidates | ✅ | T-codes, rule codes, kept-apart note; Q04 |
| 10.2 Risk and opportunity rows | ✅ | One row per side, never netted; opportunity needs source topic (Q05) |
| 10.3 Sub-topics | ✅ | A topic merged into a lead follows the lead's candidate automatically as a non-lead member, audited with an automatic reason |
| 10.4 Funnel view | ✅ | |
| 11.1 Scoring screen | ✅ | Anchors and AMD bands, live preview through the engine, reason per factor change, history |
| 11.2 Engine rules | ✅ | All seven rules, unit tested |
| 11.3 Chosen horizon | ✅ | Proposed horizon, override needs a reason |
| 11.4 Run the engine | ✅ | Background (RQ) or inline; snapshots; run selector; results read-only |
| 11.5 Distance to High | ✅ | |
| 11.6 Quadrant comparison | ⬜ | Quadrant rule definition needed |
| 11.7 Provisional flag | ✅ | |
| 11.8 Rationale templates | ✅ | Placeholders (`{row.score}`, `{row.rating}`, `{K01-R.rating}`, `{pct_pbt}`, `{ratings.High}`…) filled from the run in the client workbook's Narrative sheet; "Preview with numbers" on Scoring; unknown placeholders are a Q01 warning |

## Epics 12–17
| Story | Status | Note |
|---|---|---|
| 12 Investor survey | ⬜ | Needs the Layer 4 survey definitions (questions and the "D" rule) |
| 13 Workshop | ✅ | Workshop mode with tagged audit (13.1), decisions (13.2, Q15), workshop pack (13.3), release to bank (13.4), Locked (13.5) |
| 14 Checklist, gaps, roadmap | ⬜ | P2, depends on the 204-question bank |
| 15.1 Generic Excel import/export | ✅ | Topics, scoring rows, information requests, value chain and funding: download, edit, upload, preview (added / changed / archived / problems), one reason for the import, each change audited with the import ID |
| 15.2 Final topic list | ✅ | From the run |
| 15.3 Materiality matrix | ✅ | Circles/diamonds, score lines 12 and 8, hover, click → lineage, SVG/PNG export |
| 15.4 Topic journey | ✅ | |
| 15.5 Client Excel and export register | ✅ | Values only, cover with version/run/hashes, auto version, blocked on errors, file hash |
| 15.6–15.7 Word and slides | ✅ | Word report and slide pack in Triple I design, from a run |
| 16.1 Checks engine | ✅ | Q01–Q17 all implemented. Q08 reads every client workbook back against its run; Q14 covers request and topic links (the 204-question checklist links will join it when that bank is loaded) |
| 16.2 Accepted warnings | ✅ | |
| 17 Multi-bank and annual cycle | ⬜ | P3 |

## Epic 18: ID Bank pilot
| Story | Status | Note |
|---|---|---|
| 18.1 Seed from V15 | ⬜ | Needs the V15 workbook; a fictional Demo Bank is seeded instead |
| 18.2 Golden regression | ⬜ | Write once V15 is loaded: 13 rows ±0.01, 5/7/1 ratings, funnel 75 → 43 → 8 + 6 → 15 → 11 → 13 |
| 18.3 Known-issue fixes | 🟡 | Version numbers automatic, placeholders + Q01, topic IDs, Q05, Q09 are built; data fixes apply at import |
