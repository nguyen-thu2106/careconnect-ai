from fastapi import FastAPI

app = FastAPI(title="CareConnect AI")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
