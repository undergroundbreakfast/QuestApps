#!/usr/bin/env python3
"""
Startup script for Lab QA IQR Monitoring System
Uses uvicorn (ASGI) instead of gunicorn (WSGI) for FastAPI
"""
import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host="0.0.0.0", 
        port=5000,
        reload=True,
        log_level="info"
    )