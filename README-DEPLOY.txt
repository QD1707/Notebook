NOTEBOOK - GitHub / Render

1. Upload the extracted contents to the root of a new GitHub repository.
   Do not upload personal data/, SQLite files or secrets.
2. Render Dashboard > New > Web Service > connect repository.
   Runtime: Python 3. Build: pip install -r requirements.txt
   Start: gunicorn --workers 1 --threads 4 --bind 0.0.0.0:$PORT passenger_wsgi_upgrade:application
3. For persistent data use a paid instance and persistent disk mounted at
   /opt/render/project/src/data (assuming repository root is service root).
4. Environment: GHICHU_ORIGIN=https://YOUR-SERVICE.onrender.com (no trailing slash).
   Optional GOOGLE_CLIENT_ID: your Google OAuth web client ID; configure the
   same HTTPS origin in Google Cloud Console.
5. Use the public HTTPS URL, not file:// or localhost, on every client.
   Each person uses a separate account and joins the same family code.
   Only notes marked Share are synchronized. Use test data, not sensitive data.
6. Local Windows run: python -m pip install -r requirements-personal.txt
   python app.py --host 127.0.0.1 --port 8000
   Open http://localhost:8000

Existing local data is not copied to hosting automatically. Back it up first.
Do not commit local data or accounts to GitHub. Render Free has ephemeral disk.
