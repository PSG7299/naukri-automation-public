# Your CV

Put your CV here as a **PDF or Word (.docx)** file, any name. If there are
several, the newest one is used. To update it, upload the new file here (on
GitHub: **Add file → Upload files**), or replace it on your PC and push.

What the bot does with it:
- **Job matching:** at the start of every Naukri and LinkedIn run, skills your CV
  mentions are added to the ones in your settings, so a job is matched against
  your CV even if a skill isn't in the settings. Turn this off with
  `"cv_skills_from_cv": false`. Answers to recruiters' questions still come only
  from your settings.
- **LinkedIn:** uploads it when an Easy Apply form says a resume is missing.
- **The details form** (`my-details/MY-DETAILS.txt`) reads it too.

**Your CV has your phone number and email, so keep this repo PRIVATE.** Anyone
with access to the repo can read the CV. The Checks workflow fails if a CV is
ever pushed to a public repo. Never put a CV in the public template.
