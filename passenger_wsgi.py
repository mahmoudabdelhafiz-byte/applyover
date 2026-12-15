"""Entry point for MochaHost cPanel → "Setup Python App" (Phusion Passenger, WSGI).

Passenger only speaks WSGI, FastAPI is ASGI, so a2wsgi bridges the two.
Application startup file: passenger_wsgi.py     Application entry point: application
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from a2wsgi import ASGIMiddleware  # noqa: E402

from app.main import app  # noqa: E402

application = ASGIMiddleware(app)
