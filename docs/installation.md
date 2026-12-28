# Installing AcadStack

This guide takes you from an empty server to AcadStack running at `https://acadstack.example.edu/acadstack/`, with email, HTTPS, backups and a tested restore.

It is for a new installation of version 1.0.0. The system administrator does steps 1 to 9 and 11, and the academic office does step 10. To try AcadStack on your own computer, use the [demo steps](https://github.com/acadstack/acadstack/blob/main/DEMO_DEPLOY.md) instead.

```
Browser --443--> nginx (host) --> 127.0.0.1:5300 backend --> db (Postgres 17)
                                                         --> frec_service (faces)
```

## Contents

1. [Decide and request first](#1-decide-and-request-first)
2. [Server](#2-server)
3. [Prepare the operating system](#3-prepare-the-operating-system)
4. [Install Docker](#4-install-docker)
5. [Configure and start](#5-configure-and-start)
6. [HTTPS](#6-https)
7. [First login and email](#7-first-login-and-email)
8. [Backups](#8-backups)
9. [Monitoring and load test](#9-monitoring-and-load-test)
10. [Set up the university](#10-set-up-the-university)
11. [Go-live check and routine work](#11-go-live-check-and-routine-work)

Replace `acadstack.example.edu` and the other `example.edu` names, and everything in `<ANGLE BRACKETS>`, with your own values.

## 1. Decide and request first

These can take days to arrive, so ask for them before you start.

| Item | Needed for |
|---|---|
| Host name, e.g. `acadstack.example.edu`, with a DNS record pointing to the server | Everything |
| TLS certificate: Let's Encrypt if port 80 of the server can be reached from the internet, otherwise from your institution | Step 6 |
| Email account for sending (see below) | Sign-in codes, password resets, daily summaries, alerts |
| Backup storage on another machine | Step 8 |
| Your network's public outgoing addresses, from the network team | Step 6 |
| A decision on face recognition. It stores students' photos and face data, so get your institution's privacy approval and the students' consent first | Step 5 |
| Named owners for the server, the backups and the academic setup | Handover |

### The email account

The account must meet all of these:

- It logs in with a user name and password on a **STARTTLS** port, normally 587. Port 465 and relays without a login do not work.
- It allows about 15 connections at the same time.
- Its daily limit covers your busiest day, normally during enrolment.
- Its sender address has SPF and DKIM set up, or sign-in codes may land in spam. Ask your mail administrator.

Estimated emails on an enrolment day:

| Users | Likely | Maximum | Added by an attack, at most |
|---|---|---|---|
| 2,000 | 2,000 | 4,700 | 2,400 |
| 5,000 | 4,900 | 11,900 | 6,000 |
| 10,000 | 9,800 | 23,700 | 12,000 |
| 15,000 | 14,600 | 35,600 | 18,000 |
| 20,000 | 19,500 | 47,400 | 24,000 |

"Likely" assumes that 30% of sign-ins use an emailed code, and "maximum" that all of them do. The last column is what somebody could cause by requesting codes for guessed login ids all day, with the limit set as in step 7.

| Kind of account | Suitable? |
|---|---|
| Bulk email service (such as Amazon SES or SendGrid), or your institution's own mail server | Yes, for any size, if its limits cover the table above |
| Google Workspace mailbox with an app password | Only up to about 800 users: [Google allows 2,000 messages a day](https://knowledge.workspace.google.com/admin/gmail/gmail-sending-limits-in-google-workspace) |
| Microsoft 365 mailbox | No. Microsoft [starts switching off password logins for sending](https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078) at the end of January 2027, and AcadStack logs in with a password |

New accounts at bulk email services often start with a low limit. Ask the service to raise it well before the first enrolment.

## 2. Server

One Linux server runs everything. It must be **x86-64 (amd64)**, because the published images do not support ARM.

| Students | CPU | RAM | SSD |
|---|---|---|---|
| Up to 5,000 | 4 cores | 8 GB | 200 GB |
| 5,000 to 20,000 | 8 cores | 16 GB | 500 GB |

These are planning estimates, not measurements. Confirm them with the load test in step 9.

- Prefer **faster cores over more cores**. The backend is a single process and keeps sign-in data in memory, so do not run several copies of it. More cores help the database and face recognition.
- Classroom photos use most of the disk. For example, 50 classes a day × 3 photos × 1 MB × 180 days is about 27 GB a year.

| | On campus | Cloud |
|---|---|---|
| Machine | A VM on a redundant host, or a server with mirrored (RAID 1) SSDs, two power supplies and a UPS | A general-purpose VM with a fixed public IP address. Avoid burstable types |
| Firewall | Campus firewall: ports 80 and 443 open to users, port 22 only from the admin network | The same rules in the security group |
| Extra protection | VM snapshots, if available | Daily disk snapshots |
| Backup copy | Another building, or cloud storage | Another region or account |

Snapshots do not replace the backups in step 8.

These connections must be allowed out:

- From the server: Docker Hub, `download.docker.com`, `github.com`, the Ubuntu package servers, your mail server, Let's Encrypt, and `fonts.cdnfonts.com` (a font for degree certificates).
- From the users' browsers: `cdn.jsdelivr.net`. Without it the pages lose their styling.

## 3. Prepare the operating system

Install Ubuntu Server 24.04 LTS, with an admin user who logs in with an SSH key. Then:

```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y nginx ufw unattended-upgrades ca-certificates curl git rsync
sudo timedatectl set-timezone Asia/Kolkata      # your time zone
timedatectl                                     # must say: System clock synchronized: yes

sudo ufw allow from <ADMIN_NETWORK> to any port 22 proto tcp
sudo ufw allow 80,443/tcp
sudo ufw enable
```

Open a second SSH session to check that you can still log in, and only then close the first. Then switch off SSH logins with a password:

```bash
echo 'PasswordAuthentication no' | sudo tee /etc/ssh/sshd_config.d/10-no-passwords.conf
sudo systemctl restart ssh
```

## 4. Install Docker

```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources <<EOT
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "$VERSION_CODENAME")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOT
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
echo '{"log-driver": "json-file", "log-opts": {"max-size": "20m", "max-file": "5"}}' | sudo tee /etc/docker/daemon.json
sudo systemctl restart docker
sudo docker run --rm hello-world
```

The `daemon.json` line stops the logs from filling the disk.

## 5. Configure and start

```bash
sudo git clone --branch v1.0.0 https://github.com/acadstack/acadstack.git /opt/acadstack-src
sudo mkdir -p /opt/acadstack
cd /opt/acadstack
sudo cp /opt/acadstack-src/docker-compose.yml /opt/acadstack-src/app_env_vars.env .
sudo chmod 600 app_env_vars.env
openssl rand -hex 24     # for POSTGRES_PASSWORD
openssl rand -hex 32     # for SECRET_KEY
sudo nano app_env_vars.env
```

Set these in `app_env_vars.env`:

| Variable | Value |
|---|---|
| `POSTGRES_PASSWORD` | The first random value. Set it **before the first start**: editing it later does not change the database's password |
| `SECRET_KEY` | The second random value. If it is blank, every restart logs everyone out |
| `TZ` | Your time zone. Enrolment windows open and close by it |
| `EMAIL_USER`, `EMAIL_HOST`, `EMAIL_PORT` | The email account from step 1 |
| `EMAIL_PASSWORD` | Its password. Keep the single quotes around it: without them, a `$` or ` #` cuts the password short. Write a `'` inside the password as `\'` |
| `EMAIL_FROM` | The sender's address. Needed only if `EMAIL_USER` is not an email address, as with Amazon SES and SendGrid |
| `EMAIL_DRYRUN` | Leave it `true` for now, so that no email is sent. Step 7 changes it |
| All others | Leave them as they are |

Keep a copy of this file in your institution's password manager.

Start AcadStack:

```bash
sudo docker compose --env-file app_env_vars.env up -d
sudo docker compose --env-file app_env_vars.env ps
sudo docker compose --env-file app_env_vars.env logs backend | grep "Created the superuser"
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5300/acadstack/index.html     # 200
```

- The backend may restart a few times while the database prepares itself. If a command shows nothing yet, wait a minute and repeat it.
- The third command shows the password of `admin`. AcadStack prints it only once, on the first start, so **store it now**.
- If you do not use face recognition, write `up -d db backend` instead of `up -d` here and in later steps. The photo features then do not work.

> **Never run `demo_data.py` on this server.** It deletes the whole database. Use another machine for demos and training.

## 6. HTTPS

With Let's Encrypt, get the certificate like this:

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot certonly --nginx -d acadstack.example.edu --deploy-hook "systemctl reload nginx"
```

With a certificate from your institution, copy the full chain and the key to the server and use their paths below. Put the expiry date in a shared calendar.

Create `/etc/nginx/sites-available/acadstack`:

```nginx
# The university's own public (outgoing) addresses. Many users share each one.
geo $campus {
    default         0;
    203.0.113.0/28  1;                 # replace with yours; one line per range
}
# A limit ignores requests whose key is empty.
map $campus $outside_ip { 0 $binary_remote_addr; 1 ""; }
map $campus $campus_ip  { 0 ""; 1 $binary_remote_addr; }
limit_req_zone $outside_ip zone=outside:10m rate=10r/s;
limit_req_zone $campus_ip  zone=campus:1m   rate=30r/s;
limit_req_status 429;

server {
    listen 80;
    server_name acadstack.example.edu;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name acadstack.example.edu;
    ssl_certificate     /etc/letsencrypt/live/acadstack.example.edu/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/acadstack.example.edu/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    add_header Strict-Transport-Security "max-age=31536000" always;

    client_max_body_size 16m;          # the application's own upload limit
    proxy_read_timeout 180s;           # face matching and large PDFs are slow
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_cookie_flags ~ secure httponly samesite=lax;

    location = / { return 302 /acadstack/; }
    location ~ ^/acadstack/(login|login_with_code|send_login_code|gen_prk|reset_password)$ {
        limit_req zone=outside burst=100 nodelay;
        limit_req zone=campus  burst=300 nodelay;
        proxy_pass http://127.0.0.1:5300;
    }
    location / { proxy_pass http://127.0.0.1:5300; }
}
```

Switch it on:

```bash
sudo ln -s /etc/nginx/sites-available/acadstack /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
sudo certbot renew --dry-run                    # Let's Encrypt only
```

**Enter your university's outgoing addresses under `geo`.** Include any private ranges from which campus users reach this server directly. Otherwise the whole campus shares the limit meant for one outside address, and students may be refused when enrolment opens.

These limits only stop floods of sign-in requests from overloading the server. AcadStack itself limits the number of emails, whatever the address. A refused request has status 429 in `/var/log/nginx/access.log`. Mobile networks also put many users behind one address, so raise the outside rate if students on mobile data are refused.

**Check from another computer** that the site opens over HTTPS, and that ports 5300, 5432 and 5060 do not answer, for example with `nc -vz acadstack.example.edu 5432`.

## 7. First login and email

1. Open `https://acadstack.example.edu/` and log in as `admin` with the password from step 5.
2. Change the password (the key icon at the top right).
3. In **Users → Find User**, open `admin` and enter a real email address.
4. In **University → Settings**, set:
    - `app_url` to `https://acadstack.example.edu/acadstack/`
    - `help_email` to the address for help requests
    - `signin_email_hourly_limit` to about 5% of your number of users, and higher on days when many people sign in for the first time
    - `daily_summary_enabled` and `summary_hours`, as you decide. [Settings](university_setup.md#4-settings) explains them.
5. In `app_env_vars.env`, set `EMAIL_DRYRUN=false`. Then apply it:

    ```bash
    cd /opt/acadstack
    sudo docker compose --env-file app_env_vars.env up -d
    ```

6. Log out. Enter `admin`, press **Email me a sign-in code**, and sign in with the code. If no email arrives, look for the reason in the log:

    ```bash
    sudo docker compose --env-file app_env_vars.env logs --tail 100 backend
    ```

Never set `LOG_LEVEL=DEBUG` on this server. With `EMAIL_DRYRUN=true` it writes sign-in codes and password reset keys to the log.

## 8. Backups

Back up three things: the database, the folder `/opt/acadstack/uploads`, and `app_env_vars.env` (step 5).

Create `/usr/local/sbin/acadstack-backup`, owned by root, with mode 700. Root needs an SSH key for the backup machine.

```bash
#!/bin/bash
set -euo pipefail
cd /opt/acadstack
DEST=/var/backups/acadstack
REMOTE=backup@backup.example.edu:/srv/acadstack
mkdir -p "$DEST"; chmod 700 "$DEST"
F="$DEST/db_$(date +%F_%H%M).dump"
# Database first, so that every file it refers to is in the copy of the uploads.
docker compose --env-file app_env_vars.env exec -T db \
  sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > "$F.part"
mv "$F.part" "$F"
rsync -a --exclude '*.part' --exclude last_success "$DEST/" "$REMOTE/db/"
rsync -a uploads/ "$REMOTE/uploads/"
# Reached only if both copies worked. The monitoring checks its age (step 9).
date > "$DEST/last_success"
rsync -a "$DEST/last_success" "$REMOTE/"
find "$DEST" -name 'db_*' -mtime +14 -delete
```

On the backup machine, create the folder `/srv/acadstack`. Run the script once by hand, and check that the dump, the uploads and the file `last_success` arrived. Then schedule it in `/etc/cron.d/acadstack`:

```
MAILTO=sysadmin@example.edu
30 1 * * * root /usr/local/sbin/acadstack-backup
```

- `MAILTO` needs a working mail program on the server. Without one, only the alert on `last_success` in step 9 tells you that a backup failed.
- Run the backup more often during enrolment and grade submission. If the server fails, you lose everything since the last backup.
- Encrypt the backup storage, and decide how long it keeps old dumps. The script deletes only the server's own copies, after 14 days.

### Restore

Use the same AcadStack version that made the dump. To rehearse, prepare a spare machine with steps 3 to 5 and **leave `EMAIL_DRYRUN=true` there**. Otherwise the copy emails your real users.

```bash
cd /opt/acadstack
C="sudo docker compose --env-file app_env_vars.env"
$C stop backend
$C exec -T db sh -c 'dropdb --if-exists --force -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
$C exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --exit-on-error' < db_<DATE>.dump
sudo rsync -a <BACKUP>/uploads/ uploads/
$C up -d backend
```

This **replaces the whole database** of the machine you run it on. Afterwards, log in with a password from the original system, and open a student's photo or document.

**Do not go live until one restore has worked.**

## 9. Monitoring and load test

Set up alerts for these:

- `https://acadstack.example.edu/acadstack/health` does not return status 200. It covers nginx, the backend and the database.
- Disk use is above 80%.
- The file `/srv/acadstack/last_success` **on the backup machine** is more than 26 hours old. Do not check the dumps on the server instead: they are new even when copying them fails.
- The certificate has less than 21 days left.
- The backend's log has one of these messages:

| Message | Meaning |
|---|---|
| `Error when sending Email` | An email could not be sent. The user is not told |
| `the hourly limit is used up` | Some users asked for a sign-in code or reset key and got no email. Either `signin_email_hourly_limit` is too low, or somebody is requesting codes for other people |

The log is deleted when the container is replaced, which happens on every upgrade and every change to `app_env_vars.env`. To keep it, first run `sudo sh -c 'docker logs acadstack_backend > /root/acadstack-$(date +%F_%H%M).log 2>&1'`. It can hold personal data, so keep it confidential.

**Run a load test before the first enrolment**, on a separate machine with made-up users and `EMAIL_DRYRUN=true`. Imitate the students you expect in the busiest ten minutes: they sign in, list the courses and enrol. If it is slow, move to faster cores, or open enrolment to one batch at a time. Also check that nginx refuses nobody (status 429).

Separately, time a few real sign-in codes to staff mailboxes. Before the enrolment day, ask students to set a password, so that slow email does not keep them out.

## 10. Set up the university

The academic office follows [Setting up your university](university_setup.md), in the order of its [section 11](university_setup.md#11-a-suggested-order-and-a-final-check). Three points matter for the installation:

- **Email addresses must be correct.** Whoever reads the registered mailbox can sign in as that user.
- **First sign-ins need emails.** Users added from a file get no email and have no known password. Tell them their login id, and to press **Email me a sign-in code** on the login page. Spread the first sign-ins over several days, or raise `signin_email_hourly_limit` for those days.
- **Your own certificates and grade sheets.** To replace a layout, put a template with the same file name in `/opt/acadstack/uploads/report_templates/`. The originals are in `/opt/acadstack-src/api_service/report_templates/`.

## 11. Go-live check and routine work

Check each line before you give users the address:

- HTTPS works, and ports 5300, 5432 and 5060 are closed from outside.
- The `admin` password is changed, and at least two named people have administrator accounts.
- A sign-in code reaches a student's address within a minute, and not in spam.
- The email account's daily limit covers the busiest day (step 1).
- If summaries are on, a test student and a test instructor each received one.
- After `sudo docker compose --env-file app_env_vars.env up -d --force-recreate`, users are still logged in and an uploaded photo still opens.
- Last night's backup is on the other machine, and a restore has worked.
- A test student can enrol in a test offering, a grade can be entered, and a grade sheet PDF opens.
- AcadStack comes back by itself after the server restarts.
- The load test is done, and alerts reach a person.

| When | Do |
|---|---|
| Weekly | Check the backups, the disk space and the backend's log |
| Monthly | Install OS updates and restart the server outside working hours. For database fixes, run `sudo docker compose --env-file app_env_vars.env pull db` and then `up -d` |
| Each semester | Rehearse a restore, and review who holds administrator roles |

### Upgrade AcadStack

1. Read the release notes, and try the upgrade on a restored copy (step 8), with `EMAIL_DRYRUN=true`.
2. Run the backup, and save the log (step 9).
3. Change the two AcadStack image tags in `docker-compose.yml`.
4. Run `sudo docker compose --env-file app_env_vars.env pull`, then the same command with `up -d`. AcadStack updates the database when it starts.
5. Check `logs backend` for errors, then log in.

Do not change the major version of Postgres (17) this way. That needs a dump from the old version and a restore into the new one.

### Go back to the old version

Database updates cannot be undone, so going back means restoring the backup made before the upgrade. **Everything entered since that backup is lost.**

1. Save the log (step 9). It shows what went wrong.
2. Change the two image tags in `docker-compose.yml` back. Do this before the restore, or the new version updates the restored database again.
3. Run the commands under [Restore](#restore), with the dump made before the upgrade.
4. Run `up -d` as in step 5, so that the face service also goes back. Check `logs backend` for errors, then log in.
