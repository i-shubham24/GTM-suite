# Each service starts independently. Run each in its own terminal.
.PHONY: api web web-prod worker test

api:       ## FastAPI backend on :8000 (auto-reload)
	scripts/start-api.sh --reload

web:       ## Next.js dashboard on :3000 (set API_ORIGIN to point at a different API)
	scripts/start-web.sh

web-prod:  ## Build + run Next.js in production mode
	scripts/start-web.sh prod

worker:    ## 24/7 polling worker
	scripts/start-worker.sh

test:
	.venv/bin/python -m pytest
