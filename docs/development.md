# Developer guide

This page explains how to run AcadStack from source, test it, and build its Docker images. To only try it, use the [demo steps](https://github.com/acadstack/acadstack/blob/main/DEMO_DEPLOY.md). To learn how the code is organised, read [Architecture](architecture.md).

Before you send a change, read [CONTRIBUTING.md](https://github.com/acadstack/acadstack/blob/main/CONTRIBUTING.md).

## What you need

- git
- Python 3.13
- Node.js 22.12 or later
- PostgreSQL 17, installed or in a container
- cmake and a C++ compiler, only to run the face recognition service outside Docker

## Set up the workspace

1. Get the source:

    ```bash
    git clone https://github.com/acadstack/acadstack.git
    cd acadstack
    ```

2. Create a Python environment and install the backend's packages:

    ```bash
    python3.13 -m venv ~/.venv/AcadStack
    source ~/.venv/AcadStack/bin/activate
    pip install -r api_service/requirements-dev.txt -c api_service/constraints.txt
    ```

3. Install the web application's packages:

    ```bash
    cd webapp && npm ci && cd ..
    ```

**On macOS**, WeasyPrint, which makes the PDF reports, needs a native library. Run `brew install pango`, and set `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib` when you run the server or the tests. Without it, `tests/test_reports_pdf.py` is skipped.

## Run the application

1. **Create a database user** that may create databases. For a local server, with the user name and password that the sample files use:

    ```bash
    createuser --createdb --pwprompt app_user
    ```

2. **Set the environment.** The server reads its settings from environment variables. Copy the sample file, and set `DB_HOST` and `FREC_HOST` to `localhost` in the copy:

    ```bash
    cp app_env_vars.env .env
    ```

    Git ignores this copy, so your passwords stay out of commits.

3. **Load it** in the shell in which you run the server. `set -a` passes the variables on to programs started from that shell:

    ```bash
    set -a; source ./.env; set +a
    ```

4. **Build the web application**, and copy it to where the backend serves it from. Repeat this after each change in `webapp/`:

    ```bash
    (cd webapp && npm run build) && mkdir -p api_service/app && cp -R webapp/dist/. api_service/app/
    ```

5. **Create the demo data.** `demo_data.py` takes its database connection from the file you name, not from the environment. In `api_service/config.json`, set `host` under `db_args` to `localhost`. **The script drops and creates the database named there.**

    ```bash
    cd api_service
    python demo_data.py config.json
    ```

    To start with an empty database instead, create it with `createdb -O app_user acadstack_db` and skip the script. When the server starts, it creates the tables and a superuser `admin`, and prints the password once.

6. **Start the server** from `api_service/`:

    ```bash
    python main.py
    ```

7. Open <http://localhost:5300/acadstack/>. With the demo data, log in as `acad.user` with the password `abcd1234`. The port is `APP_PORT`.

**Emails** are not sent while `EMAIL_DRYRUN` is `true`. To read them in the log, with their sign-in codes and password reset keys, run `export LOG_LEVEL=DEBUG` before you start the server. Use this for development only.

**The face recognition service** is needed only for attendance from photos. In a separate Python environment, with the same variables loaded:

```bash
cd frec_service
pip install -r requirements.txt
python run.py
```

## Run the tests

The backend tests need a PostgreSQL database of their own, whose content they delete. Create it once:

```bash
createuser acadstack_test
createdb -O acadstack_test acadstack_test
```

The connection settings are in `api_service/tests/config_test.json`. Then:

```bash
cd api_service
pytest                                  # all tests
pytest tests/test_auth.py               # one file
pytest tests/test_auth.py::test_login   # one test
```

To check the code of the web application, run `npm run lint` in `webapp/`. It also corrects what it can.

## Change the database structure

The tables come from the numbered SQL files in `api_service/migrations/`. When you change a model, add a new numbered file. Do not edit a file that has been released. The server applies new files when it starts; `python migrate.py config.json` does the same by hand.

## Change the dependencies

`api_service/requirements.txt` lists the packages the backend needs, `requirements-dev.txt` adds the test tools, and `constraints.txt` pins every version. After you change one of the first two, update the pins with [uv](https://docs.astral.sh/uv/):

```bash
cd api_service
uv pip compile requirements-dev.txt --universal --python-version 3.13 --no-header -o constraints.txt
```

## Build the Docker images

To build the images and start them on your computer:

```bash
docker compose -f docker-compose-local.yml --env-file app_env_vars_debug.env up -d --build
```

To build for a server with another processor type, for example an amd64 server from an Apple M-series Mac, name the platform. Run this in the top folder of the source, with your own registry and tag:

```bash
docker buildx build --platform linux/amd64 -t registry.example.edu/acadstack-backend:test -f api_service/Dockerfile --push .
docker buildx build --platform linux/amd64 -t registry.example.edu/acadstack-frec-service:test -f frec_service/Dockerfile --push .
```

`--push` sends the image to the registry, so log in there first. To keep it on your computer, use `--load`.

## Work on the documentation

The website <https://acadstack.github.io/> is made from the Markdown files in `docs/` with [MkDocs](https://www.mkdocs.org/) and [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/). It describes the latest release.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-docs.txt
mkdocs serve            # preview at http://127.0.0.1:8000/
mkdocs build --strict   # any warning is an error
```

- Add a new page to `nav` in `mkdocs.yml`, or readers cannot reach it.
- Link to other pages and to images with relative paths, such as `university_setup.md#4-settings`. They work on GitHub and on the website.
- The versions of the tools are pinned in `requirements-docs.txt`.
