# Deployment

## Quick install on a new server

On a fresh Ubuntu server with 4 GB of memory, in the project folder:

```
sudo bash deploy/install.sh                 # address based on the server's IP
sudo bash deploy/install.sh lab.example.org # or your own domain, already pointed at the server
```

It installs Docker, creates the passwords, turns on HTTPS, sets a daily backup and prints the address and sign-up code. Run it again after replacing the code to update; `.env` and the data are kept. The sign-up code is in `.env` as `SIGNUP_CODE`.

Without a domain the address uses sslip.io, a free public service that turns an IP address into a host name. Use your own domain for long-term work.

The daily backups stay on the same server, so download a copy regularly.

## Doing it by hand

1. Put an HTTPS reverse proxy (Caddy, Nginx or your host's load balancer) in front of port 3000.
2. Set `ENVIRONMENT=production`. The session cookie then works over HTTPS only.
3. Use a new `SECRET_KEY` and a strong `POSTGRES_PASSWORD`.
4. **Register your own account first.** The first account becomes the administrator, and set `SIGNUP_CODE` so that strangers cannot register.
5. Keep the API and database ports closed. Compose publishes only the web server.
6. Set up and test backups.

Do not run several training workers: at start-up a worker returns interrupted runs to the queue, which assumes it is the only one.

## Backups

The database and the files volume belong together. Back up both at the same time.

```
docker compose exec -T db pg_dump -U adslab -Fc adslab > adslab.dump
docker compose cp api:/data ./files-backup
```

Restore into an empty installation:

```
docker compose up -d db
docker compose exec -T db pg_restore -U adslab -d adslab --clean --if-exists < adslab.dump
docker compose up -d
docker compose cp ./files-backup/. api:/data
docker compose exec -u root api chown -R app /data
```

## Update

`docker compose up --build -d`. Migrations run before the API starts. Back up first.

## Supabase

- **Database:** set `DATABASE_URL` to the Supabase connection string, starting with `postgresql+psycopg://`.
- **Sign-in and files:** the app uses its own accounts and local storage. Supabase Storage would need a class with the same `put`, `get` and `path` methods as `LocalStorage` in `backend/app/services/storage.py`.

## Security notes

- Passwords are hashed with Argon2. Signing out or changing a password ends every session.
- Rate limits are kept in memory, per API process. With several processes, move them to a shared store.
- Uploads are checked for type, content signature and size.
- There is no email service, so no email verification or password reset by email.
- With `ANTHROPIC_API_KEY` set, assistant questions send matching paper passages and project results to Anthropic. Leave it empty if your data must not leave your server.
