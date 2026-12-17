# worker

The background worker (RQ) runs engine runs and other long jobs. It uses the same
image as the API (`api/Dockerfile`) with a different start command:

    python -m app.worker

Code lives in `api/app/jobs.py` and `api/app/worker.py`. On Railway, create a
service from this repository and set its config file to `/worker/railway.json`.
