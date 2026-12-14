"""Native web entrypoint with administration routes and the existing application."""
from app.main import app
from app.admin.api import router

if not getattr(app.state,'admin_router_registered',False):
    app.include_router(router)
    app.state.admin_router_registered=True
