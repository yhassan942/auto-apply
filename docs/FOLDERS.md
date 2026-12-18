# Folder map

What lives where in this repository, and where your own data is kept. Update this file whenever a folder or module is
added, moved or removed.

## Top level

| Path | What it holds |
|---|---|
| `src/aihawk/` | The app itself: finding jobs, scoring them, tailoring the resume and filling application forms. See [the code, by area](#the-code-by-area) below. |
| `src/aihawk/plugins/` | One Markdown file per job site (Workday, Greenhouse, Lever...): what the form-filling model is told about that site's forms. |
| `src/aihawk/templates/` | `resume.tex`, the LaTeX template tailored resumes are typeset with. |
| `tests/` | The automated tests, one file per area (`test_jobs.py` for the search, `test_tui.py` for the screens...). `fakes.py` holds the scripted model and browser the tests use instead of the network. |
| `docker/` | Everything for running AIHawk in Linux, on a Mac or Windows: the image (`Dockerfile`), the container settings (`compose.yml`), what starts inside it (`entrypoint.sh`) and the launcher you run (`start.sh` on a Mac or Linux, `start.ps1` on Windows). |
| `docs/` | Documentation: this map, settings (`configuration.md`), job sites (`sites.md`), job data sources (`data-sources.md`) and site plugins (`plugins.md`). |
| `pipeline/` | The upstream project's job-database builder. It runs on GitHub every five hours and publishes the shared job list AIHawk downloads. Not run on your Mac. |
| `assets/` | Images for the README. |
| `.github/` | The upstream project's GitHub workflows and templates. |
| `run.sh`, `run.ps1` | The upstream project's one-line installers. They install the **upstream** AIHawk from GitHub, not this copy; use `docker/start.sh` (or `docker\start.ps1` on Windows) instead. |
| `pyproject.toml` | The Python package: its dependencies and the `aihawk` and `aihawk-batch` commands. |

## Your data (never in this repository)

Everything about you stays on your Mac, in `~/.aihawk/`. The Docker container uses that same folder.

| Path | What it holds |
|---|---|
| `~/.aihawk/aihawk.yaml` | Your settings: the models, places, remote choice, and the search plan read from your resume. |
| `~/.aihawk/keys.yaml` | API keys you pasted into AIHawk, readable by you alone. |
| `~/.aihawk/cv.md` | Your resume as text, read from the file you gave. |
| `~/.aihawk/applied.csv` | Every application sent, as a spreadsheet. |
| `~/.aihawk/browser-profile/` | The application browser's profile: its sign-ins, such as your mailbox. |
| `~/.aihawk/data/jobs.db` | Jobs found, scores, applications, your answers (email, phone, visa), costs and site accounts. |
| `~/.aihawk/data/cvs/` | Your original resume, and every tailored one in `tailored/` once you tailor. |
| `~/.aihawk/data/browser/` | The browser server's working files. |
| `~/.aihawk/data/library/` | The downloaded shared job list. |
| `~/.aihawk/data/secret.key` | The key that encrypts the job-site account password. |
| `~/.aihawk/data/trace.log` | A step-by-step log of each application, with timings. |

## The code, by area

All of these are in `src/aihawk/`. A later stage may move each area into its own subfolder; until then, this table is the
grouping.

| Area | Files | What they do |
|---|---|---|
| **Starting the app** | `cli.py`, `__main__.py`, `batch.py` | `aihawk` opens the terminal app; `aihawk-batch` runs it with no screen. |
| **Settings and your data** | `config.py`, `store.py`, `secret.py` | Read `aihawk.yaml`; keep jobs, answers and accounts in `jobs.db`; encrypt the account password. |
| **Reading your resume and answers** | `profile.py`, `questions.py` | Turns your resume into the search plan, places and contact answers, saves Settings changes, and lists the common form questions asked once. |
| **Finding jobs** | `library.py`, `database.py` | Download the shared job list; search it by job titles, places and remote. |
| **Scoring jobs** | `scoring.py` | Asks the decision model how well each job fits your resume, from 1 to 5. |
| **Checking a job is real and in reach** | `level.py`, `repeats.py`, `liveness.py`, `preflight.py`, `employer.py` | Before a job is scored or shown: whether it is above your level, whether it repeats one already listed, whether it is still open, and whether it is behind a sign-in; then, before applying, the employer's own form. |
| **Dealbreakers** | `dealbreakers.py` | What rules a job out for you before it is scored: pay under your minimum, no visa sponsorship when you need it, a required clearance, or a job type you left out. |
| **Tailoring the resume** | `tailor.py`, `render.py` | Rewrite the resume for one job from your CV only, then typeset it as a one-page PDF. |
| **Filling application forms** | `apply.py`, `form_tools.py`, `quickfill.py`, `known.py`, `drivers.py`, `plugins.py`, `replay.py`, `recorder.py`, `signin.py` | Drive the browser through a form: answers known without a model, site-specific code, saved fills to replay, Workday sign-in, and the model for the rest. |
| **The browser** | `browser_server.py`, `readiness.py` | Start the browser at a human typing pace; check this computer can run it. |
| **The AI model** | `llm.py` | Calls any provider (DeepSeek here) straight from your machine. |
| **Follow-up** | `outreach.py` | Drafts a short note to the recruiter for you to send yourself. |
| **The terminal screens** | `tui.py`, `screens.py`, `session.py` | The terminal app (`tui.py`), its dialogs (`screens.py`), and the search session they drive (`session.py`). |
| **The web app** | `web/server.py`, `web/runner.py`, `web/settings.py`, `web/onboarding.py`, `web/dashboard.py`, `web/pages/`, `web/static/` | The same work in a browser page served from this computer only (`aihawk --web`): the server, the runner that applies and runs Autopilot for it, the Settings and Questions forms, the first-run setup, the dashboard's numbers, its HTML pages, and their style and live script. |
| **Costs and diagnostics** | `usage.py`, `telemetry.py`, `errors.py`, `text.py` | Token costs, usage counted locally only, error reports kept on your Mac, and text clean-up. |
