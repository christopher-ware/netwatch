"""REST API module for NetWatch."""
from .server import create_app, NetWatchAPI

__all__ = ['create_app', 'NetWatchAPI']
