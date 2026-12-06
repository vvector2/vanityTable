"""Scope checks per caller (docs/awsArchitecture.md, section Access), shared by the routers.

The UI reads and decides, the scan pipeline creates listings, reads and records scan jobs, the
admin client deletes. Searches: the UI reads and writes, the scan pipeline reads them.
"""

from fastapi import Depends

from app.api_layer.auth import require_scope

read = Depends(require_scope("read"))
decide = Depends(require_scope("decide"))
create = Depends(require_scope("create"))
admin = Depends(require_scope("admin"))
searches_read = Depends(require_scope("read", resource="searches"))
searches_write = Depends(require_scope("write", resource="searches"))
