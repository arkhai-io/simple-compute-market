"""Each module serves only the routers it exercises, using a local test database or service double.

The app is assembled from those routers, so importing a test does not
initialize the storefront application or start its event queue.
"""
# Fixtures live in the individual test modules.
