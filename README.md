# AHS Treasury — Public Website Deployment

This is a Flask website with a responsive HTML/CSS/JavaScript dashboard and SQLite storage.

## Included
- Responsive desktop/mobile dashboard
- Daily report date and separate dates for each receipt/expense
- Opening balance, receipts, expenses, available cash and final cash position
- Negative result: **NEED TO PAY**
- Zero or positive result: **REMAINING BALANCE**
- Add/delete transactions, voucher references and descriptions
- Password-protected login
- CSRF protection for forms and API actions
- Excel-compatible CSV export and print/PDF layout
- Render deployment configuration with a persistent disk

## Run locally
Use Python 3.10+.

```bash
python -m pip install -r requirements.txt
```

Set a local password and secret before starting.

Windows PowerShell:
```powershell
$env:AHS_PASSWORD="your-local-password"
$env:AHS_SECRET_KEY="a-long-random-secret"
python app.py
```

macOS/Linux:
```bash
export AHS_PASSWORD="your-local-password"
export AHS_SECRET_KEY="a-long-random-secret"
python app.py
```

Open `http://127.0.0.1:5000`.

## Public deployment on Render

The `render.yaml` file is a Render Blueprint. It configures:
- A Python web service running Gunicorn
- A persistent 1 GB disk mounted at `/var/data`
- The SQLite database at `/var/data/ahs_treasury.db`
- A generated Flask session secret
- A password that must be supplied privately in the Render dashboard
- `/health` as the health-check endpoint

### Deploy steps
1. Create a private GitHub repository for this project. Do not include any real company records or database file.
2. Upload the contents of this project folder to the repository root. Make sure `render.yaml` is at the root.
3. In Render, choose **New → Blueprint** and connect that GitHub repository.
4. Review the service plan and disk charges shown by Render. This configuration uses a paid web-service plan because Render persistent disks are not available on its free web-service plan.
5. When prompted, set `AHS_PASSWORD` to a strong, unique password. Do not put it in GitHub or in `render.yaml`.
6. Apply the Blueprint and wait for deployment to finish.
7. Open the generated `https://...onrender.com` URL and sign in with the password you configured.
8. Test with sample records before entering real accounts data. Export a CSV and verify it opens correctly in Excel.

### Important hosting notes
- A public URL means the login page is reachable from the internet. Financial records remain behind the login.
- The current application uses one shared staff password. For real company-wide use, consider individual staff accounts, roles, audit history and a managed PostgreSQL database before storing sensitive financial records.
- Keep the GitHub repository private. Never commit `.env`, passwords, secret keys, or `ahs_treasury.db`.
- Back up the database regularly. Render's disk is persistent, but it is not a replacement for an independent business backup.
- This SQLite setup is designed for one running web-service instance. Do not scale it to multiple instances with the same SQLite file.
- Render free web services can sleep and do not support persistent disks; the provided configuration uses paid compute and a persistent disk to protect the database between deploys/restarts.
- A custom domain can be connected later in the Render service settings.

## Security boundary
This is a deployment-ready small internal-office starter, not a fully audited accounting platform. Before putting real financial records online, have the organization's responsible IT/admin person review access controls, backups, password policy and hosting region/data-handling requirements.
