"""Portal data (portal data design). Import the adapter from here."""

from app.services.portal.adapter import MockPortal, PortalAdapter, PortalUnavailableError

__all__ = ["MockPortal", "PortalAdapter", "PortalUnavailableError"]
