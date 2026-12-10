"""The web pages and the API, in parts (Flask blueprints)."""
from . import camera, cards, lanes, pages, system

BLUEPRINTS = [pages.bp, lanes.bp, camera.bp, cards.bp, system.bp]
