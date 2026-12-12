"""Opt-in synthetic identities for local inventory development."""

import os
from dataclasses import dataclass
from secrets import compare_digest
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

CUSTOMER_A = UUID("e12f8588-3d60-4178-a6fb-17296906d9d0")
CUSTOMER_B = UUID("f001b573-c2fa-4fac-828b-b8ab975a90fa")
bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Identity:
    customer_id: UUID | None

    def require(self, customer_id: UUID):
        if self.customer_id is not None and self.customer_id != customer_id:
            raise HTTPException(404, detail="scope_not_found")


def identity(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if os.environ.get("UNICARE_LOCAL_AUTH") == "1" and credentials is not None:
        for name, customer_id in [
            ("ADMIN", None), ("CUSTOMER_A", CUSTOMER_A), ("CUSTOMER_B", CUSTOMER_B),
        ]:
            token = os.environ.get(f"UNICARE_LOCAL_TOKEN_{name}", "")
            if token and compare_digest(token.encode(), credentials.credentials.encode()):
                return Identity(customer_id)
    raise HTTPException(401, detail="authentication_required", headers={"WWW-Authenticate": "Bearer"})
