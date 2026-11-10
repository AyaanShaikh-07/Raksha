"""Standalone runner for the Raksha SIMULATION demo.

Single process on purpose: call sessions live in memory for the live call only.
    python3 raksha_app.py        ->  http://127.0.0.1:8010/raksha/
"""
import logging
import os

import uvicorn
from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from plugins.raksha.routes import router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(title="Raksha (SIMULATION - not connected to real emergency services)")
app.include_router(router)


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/raksha/")


if __name__ == "__main__":
    uvicorn.run(app, host=os.getenv("RAKSHA_HOST", "127.0.0.1"), port=int(os.getenv("RAKSHA_PORT", "8010")))
