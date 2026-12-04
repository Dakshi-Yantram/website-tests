# Hospital full-screen test (`python agent.py hims`)

Reads the screen list from the frontend source, signs in as each configured role, opens every screen listed for
that role, runs the autonomous checks, and writes one row per screen. Read-only: write requests are blocked after login.

## Windows PowerShell
Run in the website-tests folder.

```powershell
.\setup_windows.bat
.\.venv\Scripts\Activate.ps1

# 1. List every feature (no browser, no login)
python agent.py hims --list-only --frontend ..\hospital-frontend-main --backend ..\hospital-backend-main

# 2. TEST account logins are read from .env (variable names below)

# 3. Try one role first and watch it
python agent.py hims --role reception --headed --base-url hospital=https://YOUR-HOSPITAL-TEST-SITE

# 4. All configured roles
python agent.py hims --frontend ..\hospital-frontend-main --base-url hospital=https://YOUR-HOSPITAL-TEST-SITE
```
Without `--base-url` (or `HOSPITAL_URL` in .env) the built-in Elastic Beanstalk address is used, which this repo treats as
production. Use a test site with synthetic patients: reports can contain on-screen headings and messages.

## Login variable names
`RECEPTION_`, `DOCTOR_`, `HIMS_NURSE_`, `HIMS_LAB_`, `HIMS_RADIOLOGY_`, `HIMS_PHARMACY_`, `HIMS_HOSPITAL_ADMIN_`,
`HIMS_SUPER_ADMIN_`, each followed by `EMAIL` and `PASSWORD`. A role without both is reported as NO LOGIN.

## Reports (artifacts\reports)
* `auto_report_*.html` - bugs with severity, evidence, steps to reproduce
* `hims_features_*.csv` (opens in Excel) and `.md` - one row per screen

| Result | Meaning |
|---|---|
| BUG FOUND | a High or Medium finding on that screen |
| OPENED - MINOR ISSUES | Low / Info findings only |
| OPENED - NO BUG DETECTED | loaded and generic checks ran; business rules NOT verified |
| REDIRECTED | this account was sent elsewhere (no access, or a built-in redirect) |
| NEEDS RECORD | address needs a real record id and no link to one was found |
| NOT REACHED | time limit or lost session: raise `--route-minutes` |
| NO LOGIN | no working account for the roles of this screen |
| NOT ASSIGNED TO A ROLE | add it to `config/hims_roles.yml` |

Exit codes: 0 all screens tested, no bug at/above `--fail-on`; 1 bugs; 2 bad input; 3 report withheld; 4 nothing tested; 5 incomplete.

## Not covered
Saving records, billing totals, clinical rules and direct backend API tests. The endpoint list is a static reading of the source.
