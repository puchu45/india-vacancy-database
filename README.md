# India Government Vacancy Database

Public JSON feeds for **Mission ITI 2027** and **Nurse Career India**.

## Published feeds
- [ITI / B.Tech graduate vacancies](data/iti.json)
- [GNM / WBNC nursing vacancies](data/nursing.json)
- [Publisher health and coverage](data/status.json)
- [Monitored official sources](config/sources.json)

**Daily scan:** GitHub Actions at 02:30 UTC = **08:00 IST**. GitHub may delay scheduled execution. [See Actions](../../actions).

The automated crawler visits selected official government recruitment pages and extracts potential notices; it does **not** guarantee complete all-India coverage or full eligibility verification. A notice without confirmed application dates is marked **needs_review** rather than falsely labelled open.

Post-specific records are reviewed against linked official notices and application portals before setting `verification=verified` and `is_open_confirmed=true`. Even a verified open registration does **not** guarantee an individual candidate meets age, domicile, registration, medical or reservation rules.

Closing dates are compared with the India date and expired records are removed from the public feeds on refresh and nightly scan. For nursing, the **registration** deadline may be earlier than the final application-submission deadline.

## Refresh inside apps
The two HTML apps fetch these JSON files over HTTPS; their Refresh Vacancies buttons contact the repository. They do not send personal study progress or saved bookmarks to GitHub. Study progress and nursing bookmarks are stored locally in the browser; export backups before switching browser or device.

## Free services used
Public GitHub repository + GitHub Actions scheduled workflow; no paid server required for the database.

## Scanner files
- `scripts/update_vacancies.py`
- `.github/workflows/daily-vacancies.yml`

## Limitations
Some recruitment portals block automated requests or require PDF/manual verification. See `data/status.json` for failures. Scheduled ChatGPT vacancy research may also attempt to publish reviewed notices, but publishing is not established until the remote JSON file changes. Do not rely on this database alone for application deadlines.
