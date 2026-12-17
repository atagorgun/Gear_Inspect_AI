"""Compatibility import: the Klingelnberg adapter lives in :mod:`.blocked_vendor`."""

from .blocked_vendor import KlingelnbergAdapter

VENDOR_NAME = KlingelnbergAdapter.vendor_name

__all__ = ["KlingelnbergAdapter", "VENDOR_NAME"]
