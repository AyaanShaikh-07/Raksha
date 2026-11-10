# Raksha Plugin (`plugins/raksha`)

> **SIMULATION ONLY — NOT CONNECTED TO REAL EMERGENCY SERVICES**
> This module is an academic / internship prototype. It does **not** place real `112` / `108` / `100` / `101` / `911` emergency calls, dispatch real vehicles, or persist caller audio recordings.

## Running Standalone (Port `8010`)

```powershell
cd C:\Users\Asif\OneDrive\Desktop\Raksha\Internship_project
pip install -r requirements.txt
python raksha_app.py
```

- **Caller UI**: `http://127.0.0.1:8010/raksha/`
- **Responder & Analytics Dashboard**: `http://127.0.0.1:8010/raksha/responder`
- **Configuration Status**: `http://127.0.0.1:8010/raksha/config`

## Running inside a host FastAPI app

Drop the `plugins/raksha/` folder into the host repo's `plugins/` directory and mount `plugins.raksha.routes.router` under `/raksha`.

## Running Automated Tests

```powershell
cd C:\Users\Asif\OneDrive\Desktop\Raksha\Internship_project
python -m unittest tests.test_raksha -v
```
