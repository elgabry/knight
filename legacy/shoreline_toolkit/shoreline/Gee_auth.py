"""
Google Earth Engine Authentication Module
=========================================

Initializes GEE with project 'knight-484710'.
Only authenticates if credentials are missing.
"""

import ee

PROJECT_ID = 'knight-484710'

def initialize_gee():
    """Initialize GEE, authenticating only if needed."""
    try:
        # Try to initialize with existing credentials
        ee.Initialize(project=PROJECT_ID)
    except Exception:
        # Only authenticate if initialization fails
        print("Authenticating with Google Earth Engine...")
        ee.Authenticate()
        ee.Initialize(project=PROJECT_ID)
        print("Authentication complete.")

# Auto-initialize on import
initialize_gee()
