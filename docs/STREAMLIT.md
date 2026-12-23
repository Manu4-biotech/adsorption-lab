# Streamlit version

`streamlit_app.py` is a second interface to the same app. It runs the API from `backend/` inside the Streamlit process, so calculations, checks and access rules are identical. No separate server, worker or `frontend/` is needed.

## Put it online

1. Sign in at https://share.streamlit.io with GitHub.
2. **Create app**, then deploy from GitHub: this repository, branch `main`, main file `streamlit_app.py`.
3. **Advanced settings:** choose Python 3.13 or 3.12.
4. **Deploy.** The first start installs everything and takes several minutes.

Without settings the app runs in **trial mode**: it starts a temporary database that is erased when the app restarts or sleeps.

## Keep your data

Create a free PostgreSQL database, for example at https://neon.com, and copy its connection string. In the app's **Settings, Secrets** enter:

```toml
DATABASE_URL = "postgresql://user:password@host/dbname?sslmode=require"
SIGNUP_CODE = "a code you choose"
```

Save, then reboot the app. Uploaded files are stored in the same database. Keep the connection string private: it gives full access to your data. Never put it in the repository.

`ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` are optional and turn on written answers in the assistant.

The first account created in a permanent database is the administrator.

## Good to know

- Refreshing the browser signs you out. Saved work is not affected.
- An app from a public repository is public. The sign-up code keeps strangers from creating accounts.
- Community Cloud hosts apps in the United States and puts idle apps to sleep. Opening the app wakes it.
- Back up the database from your provider, or export tables from the app regularly.

## Run it on a computer

```
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Trial mode needs PostgreSQL installed and does not run as root. Otherwise set `DATABASE_URL`.
