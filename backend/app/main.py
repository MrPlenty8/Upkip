from fastapi import FastAPI

app = FastAPI(title="B2B Procurement & Fulfillment API", version="0.1.0")


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": "backend"}
