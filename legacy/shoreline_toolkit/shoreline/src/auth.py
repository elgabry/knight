"""Google Earth Engine authentication and initialization."""

import ee


def initialize_gee(project: str | None = None) -> None:
    """
    Initialize Google Earth Engine.

    Args:
        project: Optional GEE project ID. If not provided, uses default.

    Raises:
        ee.EEException: If authentication or initialization fails.
    """
    try:
        if project:
            ee.Initialize(project=project)
        else:
            ee.Initialize()
        print("Earth Engine initialized successfully.")
    except ee.EEException:
        print("Authenticating with Earth Engine...")
        ee.Authenticate()
        if project:
            ee.Initialize(project=project)
        else:
            ee.Initialize()
        print("Earth Engine initialized successfully.")
