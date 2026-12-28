# Trying AcadStack with Docker

These steps start AcadStack on your own computer with made-up data. **They are for a demo only.** To install AcadStack for real use, follow [Installing AcadStack](docs/installation.md).

## Before you start

- Install [Docker](https://docs.docker.com/engine/install/) with Docker Compose, and git.
- The images are built for x86-64 (amd64). On a computer with an ARM processor, such as an Apple M-series Mac, build them from source instead: see step 2.
- Ports 5300, 5432 and 5060 must be free. To use others, change `APP_PORT`, `DB_PORT` and `FREC_PORT` in `app_env_vars.env`.

## Start it

1. Get the files:

   ```bash
   git clone https://github.com/acadstack/acadstack.git
   cd acadstack
   ```

2. Start the containers. Their ports are open to your computer only.

   ```bash
   docker compose --env-file app_env_vars.env up -d
   ```

   To build the images from source, use this command instead. The first build of the face service compiles a library and takes several minutes. In the later steps, nothing changes.

   ```bash
   docker compose -f docker-compose-local.yml --env-file app_env_vars_debug.env up -d --build
   ```

3. Check that `acadstack_backend`, `acadstack_postgres` and `frec_svc` are running:

   ```bash
   docker ps
   ```

4. Create the demo data. **This deletes everything in the AcadStack database first.**

   ```bash
   docker exec acadstack_backend python demo_data.py config.json
   ```

   It takes a while and ends with `Done adding demo data.` The output also shows the password of the administrator account `admin`, which is created at this point.

5. Open <http://localhost:5300/acadstack/> and log in as `acad.user` with the password `abcd1234`. This account belongs to the academic office.

All demo users except `admin` have the same password. To see AcadStack as a student or a faculty member, find a login id under *Users* and log in with it.

## Good to know

- **Emails are not sent.** `EMAIL_DRYRUN=true` in `app_env_vars.env` stops them.
- **The log** is in `docker logs acadstack_backend`.
- **Without photo attendance**, you do not need the face service. Start only the other two: `docker compose --env-file app_env_vars.env up -d db backend`

## Stop it

```bash
docker compose --env-file app_env_vars.env down
```

The database stays in the folder `pgdata`, and uploaded files in `uploads`. Delete both folders to start again from nothing.
