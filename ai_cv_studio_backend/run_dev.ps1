$ErrorActionPreference = "Stop"
if (-not (Test-Path ".venv")) {
    py -3.11 -m venv .venv
}
& .\.venv\Scripts\Activate.ps1
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
}
python -m pip install --upgrade pip
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
