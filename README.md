# IT Equipment Desk

## Practical Works 7 and 8

This branch adds a backup and recovery experiment to the equipment request service from Practical Works 5 and 6. The employee form, manager review, local IT review and required decline comments use the same service and account rules.

The measured run recovered all five original requests with their full contents and decline comments. It lost the two requests entered after the snapshot and accepted a new request after recovery. Recovery took **22.619734 seconds** against an RTO of **300 seconds**. The potential data loss window was **0.540953 seconds** against an RPO of **900 seconds**. The objectives were set before the run.

- [Combined PDF report](reports/CC_PW7-8_IT_Equipment_Desk_Sila_N4250c.pdf)
- [Complete recorded experiment](evidence-pw78/experiment.json)
- [Browser actions and screenshots](evidence-pw78/)
- [Actual SQL backup](evidence-pw78/backup/equipment.sql) and [manifest](evidence-pw78/backup/equipment.json)

### Reproduce the complete experiment

Use a Linux host or VM with Docker and Python 3.10 or newer. If Docker requires elevated access, run the last command with sudo. Make sure port 8080 is available.

```sh
git clone --branch lab7-8-recovery https://github.com/ctsila/equipment-loan-desk.git
cd equipment-loan-desk
docker pull python:3.12-slim
sudo python3 tools/recovery_demo.py
```

The script builds the Docker image, creates fresh volumes with a unique run name, submits five requests through the API, makes the backup, submits two more, switches to an empty volume, restores into another fresh volume, compares the five recovered records and verifies a new write and read. Output is stored in a new `runs/<UTC timestamp>/` directory. `commands.txt` contains the exact Docker commands and output. `experiment.json` contains the original records, later records, verification responses and timings. The `backups` directory is outside the working Docker volume.

R01 is approved, R02 is declined by the manager with a comment, R03 is declined by IT with a comment, R04 awaits IT and R05 awaits the manager. R06 and R07 are created after the backup. R08 is created after recovery. Every request belongs to Maya Lim under Horizon's Plus plan. At most four requests are open before the failure, within the existing five-request allowance.

### Backup and recovery commands

These are the commands used by the runner. Replace the variable values with the paths and volume names shown in your `experiment.json`.

```sh
image=it-equipment-desk:pw78
live_volume=YOUR_RUN_live_data_volume
restored_volume=YOUR_RUN_fresh_restored_data_volume
backup_directory=/absolute/path/to/YOUR_RUN/backups
mkdir -p "$backup_directory"

docker run --rm --user 0 \
  --mount "source=$live_volume,target=/source,readonly" \
  --mount "type=bind,src=$backup_directory,target=/backup" \
  "$image" python tools/snapshot.py backup \
  /source/requests.sqlite /backup/equipment.sql

docker run --rm --user 0 \
  --mount "source=$restored_volume,target=/data" \
  --mount "type=bind,src=$backup_directory,target=/backup,readonly" \
  "$image" python tools/snapshot.py restore \
  /backup/equipment.sql /data/requests.sqlite

docker run --detach --name recovered-desk --publish 127.0.0.1:8080:8080 \
  --mount "source=$restored_volume,target=/data" "$image"
```

The backup uses SQLite's backup API to take a consistent in-memory snapshot, then exports the snapshot as SQL. Its manifest records the snapshot time, five IDs, byte count and SHA-256. Restoration checks the hash, loads the SQL into a clean database, runs `PRAGMA integrity_check` and compares the IDs with the manifest. The helper gives the database to the service user, UID 10001.

For the failure demonstration, the runner stops the live container and starts the same image with a new empty volume. It then stops that empty instance and restores into a third, fresh volume. All seven old IDs return 404 in the empty instance. After restoration, R01-R05 match every saved API field and R06-R07 return 404. The recovery timer starts just before stopping the live container and ends after a new record has been created and read successfully. It uses a monotonic clock. The loss window is failure UTC minus snapshot UTC.

### Take browser screenshots at the checkpoints

The recorded demonstration used the form for every creation and the review queues for approvals and declines. To pause a fresh run for that workflow, use `sudo python3 tools/recovery_demo.py --serve` and open the service on port 8080. A local checkpoint API is available on port 8764. `GET /fixtures` returns the test inputs. Use `POST /backup` after the first five records and their decisions, `POST /seven` after R06-R07, `POST /failure`, and `POST /restore`. Create R08 in the recovered service, then call `POST /finish` with `{"id":"R08_REQUEST_ID"}`. `GET /state` returns the saved results. The service account switcher lets you demonstrate Maya, Riley and Horizon's Singapore IT.

The record-count heading and visible request IDs were added so screenshots can be matched to the API evidence. The five recovered records are the contents of the earlier snapshot. More frequent snapshots would shorten the potential loss window. This run tests loss of the working volume while the separate backup directory remains accessible.

### Additional backend screenshots

The revised report includes the matching university title page and four further VM screenshots of backup creation, an empty store, restoration, and database/API verification. The [backend evidence](evidence-backend/) records an additional check with the same five original requests. Its new SQL dump has the same SHA-256 as the original snapshot. The recovery-time and data-loss measurements in the report refer to the original complete browser experiment.

To reproduce this additional check, first run the experiment with an explicit output directory. The commands below then stop that run's service to free port 8080 and perform the backend steps in new volumes.

```sh
sudo python3 tools/recovery_demo.py --output runs/browser-01
container=$(python3 -c 'import json; print(json.load(open("runs/browser-01/experiment.json"))["containers"]["restored"])')
sudo docker stop "$container"
sudo python3 tools/backend_evidence.py prepare
sudo python3 tools/backend_evidence.py backup
sudo python3 tools/backend_evidence.py empty
sudo python3 tools/backend_evidence.py restore
sudo python3 tools/backend_evidence.py verify
```

Each phase saves its commands and results in `local-evidence/backend`. The recorded run and screenshots in `evidence-backend` were captured from the Linux VM console. The backend check compared all five complete API objects, confirmed both later IDs returned 404 and retained the original decline comments.

## Practical Works 5 and 6

A small internal request portal for mice, second monitors, keyboards and USB flash drives. An employee sends a request to their direct manager. After manager approval it goes to the IT team for the employee’s office. The manager or IT can decline at their step by giving a reason that the employee can see. This prototype uses two fictional companies and synthetic accounts for Cloud Computing Practical Works 5 and 6.

- [Lab 5 design](docs/DESIGN.md)
- [Lab 6 results](docs/RESULTS.md)

## Run locally

Use Docker and Python 3.10 or newer for the acceptance script. The service has no Python package dependencies.

```sh
git clone --branch it-equipment-desk https://github.com/ctsila/equipment-loan-desk.git it-equipment-desk
cd it-equipment-desk
docker pull python:3.12-slim
docker build --pull=false --network=none -t it-equipment-desk:1 .
docker run --detach --name it-equipment-desk --publish 127.0.0.1:8080:8080 \
  --mount source=it-desk-demo,target=/data it-equipment-desk:1
```

Open `http://127.0.0.1:8080/`. The first run creates an empty database in `it-desk-demo`. The account switcher uses public, preconfigured **demo** tokens. Use these synthetic profiles in the form.

| Company | Employee and ID | Office | Assigned manager | IT team |
| --- | --- | --- | --- | --- |
| A · Northstar Services | Alex Morgan · `A101` | Berlin | Nora Weber | Berlin IT |
| A · Northstar Services | Priya Rao · `A102` | Singapore | Daniel Lee | Singapore IT |
| B · Horizon Design | Maya Lim · `B201` | Singapore | Riley Chen | Singapore IT |

For example, select Alex and request a second monitor. Enter `Alex Morgan`, `A101`, Berlin, and a reason such as “I need a second screen to compare tickets with system logs.” Submit, select Nora Weber and approve. Select Berlin IT under Northstar and approve again. Switch back to Alex to see the final status. Horizon’s Singapore IT is a separate account from Northstar’s Singapore IT.

To try a decline, submit another request. In the manager’s queue choose **Decline**, explain the decision and click **Confirm decline**. The request closes without going to IT. For an IT decline, approve a new request as the manager and then follow the same steps in the local IT queue. The employee can see the comment next to the reviewer who declined.

## API and checks

```sh
curl -fsS http://127.0.0.1:8080/health
curl -fsS -H 'Authorization: Bearer demo-alex' http://127.0.0.1:8080/v1/requests
curl -fsS -H 'Authorization: Bearer demo-maya' http://127.0.0.1:8080/v1/requests
```

`POST /v1/requests` accepts `equipment`, `employee_name`, `employee_id`, `office` and `reason`. `GET /v1/requests/{id}` retrieves a scoped record. The assigned manager and correct IT account use `POST /v1/requests/{id}/decision` with `{"decision":"approve"}` or `{"decision":"reject","note":"Your current keyboard can be repaired."}`. A decline requires a non-blank note of up to 200 characters. A missing or blank note returns `400 decline_reason_required` and leaves the request in its current stage. The API represents a declined request with status `rejected`. Account tokens and office assignments are in [accounts.json](accounts.json).

Run `python3 tools/acceptance.py` against a fresh database. The runner creates synthetic requests and saves the exchanges in `local-evidence/acceptance.json`. Use a separate fresh volume for this run if the form already has records. To start with a different volume, remove the demo container and rerun the Docker command with a new volume name.

## Evidence

The [evidence folder](evidence/) contains the VM build, server startup, browser actions and HTTP exchanges. Lab 6 includes screenshots of the form, review queues and employee status.
