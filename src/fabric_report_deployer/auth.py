"""Azure CLI's documented token command; never read another application's token cache."""

from __future__ import annotations

import shutil
import subprocess
import time
from typing import Callable, Protocol

from .errors import AuthenticationError
from .util import json_loads, uuid_value

FABRIC_RESOURCE = "https://api.fabric.microsoft.com"


class TokenProvider(Protocol):
    def token(self) -> str: ...


class AzureCliTokenProvider:
    def __init__(self, tenant_id: str, *, clock: Callable[[], float] = time.time) -> None:
        self.tenant_id = uuid_value(tenant_id, "tenant_id")
        self._clock = clock
        self._cached = ""
        self._until = 0.0

    def token(self) -> str:
        if self._cached and self._clock() < self._until:
            return self._cached
        executable = shutil.which("az")
        if not executable:
            raise AuthenticationError("Azure CLI is missing. Install it and sign in to your tenant.")
        try:
            completed = subprocess.run(
                [executable, "account", "get-access-token", "--tenant", self.tenant_id,
                 "--resource", FABRIC_RESOURCE, "--output", "json", "--only-show-errors"],
                shell=False, capture_output=True, text=True, timeout=30, check=False,
            )
            if completed.returncode:
                raise AuthenticationError("Azure CLI authentication failed. Run az login for the target tenant.")
            data = json_loads(completed.stdout)
            token = data["accessToken"]
            tenant = uuid_value(data["tenant"], "token tenant")
            expiry = int(data["expires_on"])
            if tenant != self.tenant_id or expiry <= self._clock() + 60:
                raise AuthenticationError("Azure CLI returned the wrong tenant or an expiring token.")
            if not isinstance(token, str) or not token or any(c.isspace() for c in token):
                raise AuthenticationError("Azure CLI returned an invalid token response.")
        except AuthenticationError:
            raise
        except Exception:
            # Never surface subprocess stderr/stdout or chained exceptions containing credentials.
            raise AuthenticationError("Cannot acquire a token. Use Azure CLI 2.54+ and sign in again.") from None
        self._cached = token
        self._until = min(self._clock() + 120, expiry - 60)
        return token
