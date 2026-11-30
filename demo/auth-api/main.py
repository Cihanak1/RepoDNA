from fastapi import FastAPI

app = FastAPI()


@app.post("/api/v1/login")
def login(email: str, role: str = "user") -> dict[str, object]:
    if not email:
        return {"ok": False, "reason": "missing_email"}
    if role == "admin":
        return {"ok": True, "scope": "admin"}
    return {"ok": True, "scope": "user"}
