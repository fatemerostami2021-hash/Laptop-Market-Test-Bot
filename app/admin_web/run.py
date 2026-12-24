"""Development runner for the local web panel."""
import uvicorn


if __name__ == "__main__":
    uvicorn.run("app.admin_web.api:app", host="127.0.0.1", port=8000, reload=False)
