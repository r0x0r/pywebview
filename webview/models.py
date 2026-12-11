from __future__ import annotations

import logging
from copy import copy
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.cookies import Morsel, SimpleCookie
from typing import Any

logger = logging.getLogger('pywebview')


class Request:
    def __init__(self, url: str, method: str, headers: dict[str, Any]) -> None:
        self.url = url
        self.method = method
        self.headers = copy(headers)

    def __repr__(self) -> str:
        return f'Request to {self.url} - {self.method}'


class Response:
    def __init__(self, url: str, status_code: int, headers: dict[str, Any]) -> None:
        self.url = url
        self.status_code = status_code
        self.headers = copy(headers)

    def __repr__(self) -> str:
        return f'Response from {self.url} - {self.status_code}'


class Cookie(SimpleCookie):
    """
    A single browser cookie returned by `Window.get_cookies()`. It is a `SimpleCookie` that holds
    one cookie, with typed read-only access to the cookie's name, value and attributes.
    """

    def load(self, rawdata: Any) -> None:
        super().load(rawdata)
        # SimpleCookie keeps the value of a flag attribute, so 'Secure=' reads as not set.
        # Browsers apply a flag whenever the attribute is present.
        if isinstance(rawdata, str) and len(self) == 1:
            morsel = self._morsel
            # Scan only the attributes after the value, which can be quoted and hold semicolons
            rest = rawdata.partition('=')[2].lstrip()
            if not rest.startswith(morsel.coded_value):
                return
            for attribute in rest[len(morsel.coded_value) :].split(';')[1:]:
                key = attribute.partition('=')[0].strip().lower()
                if key in ('secure', 'httponly') and morsel[key] == '':
                    morsel[key] = True

    @property
    def _morsel(self) -> Morsel:
        try:
            return next(iter(self.values()))
        except StopIteration:
            raise ValueError('Cookie is empty') from None

    @property
    def name(self) -> str:
        return self._morsel.key

    @property
    def value(self) -> str:
        return self._morsel.value

    @property
    def domain(self) -> str:
        return self._morsel['domain']

    @property
    def path(self) -> str:
        return self._morsel['path']

    @property
    def secure(self) -> bool:
        return bool(self._morsel['secure'])

    @property
    def httponly(self) -> bool:
        return bool(self._morsel['httponly'])

    @property
    def samesite(self) -> str | None:
        """SameSite policy in lowercase ('strict', 'lax' or 'none'), or None if not reported."""
        policy = str(self._morsel['samesite']).lower()
        return policy if policy in ('strict', 'lax', 'none') else None

    @property
    def max_age(self) -> int | None:
        """Max-Age in seconds, or None if not set. GTK and Qt can report it instead of expires."""
        raw = self._morsel['max-age']
        try:
            return int(raw) if raw != '' else None
        except (TypeError, ValueError):
            logger.debug(f'Cannot parse cookie max-age {raw}')
            return None

    @property
    def expires(self) -> datetime | None:
        """
        Expiry time as a timezone-aware datetime, or None if not set. A cookie without an expiry
        is a session cookie, unless it has max_age.
        """
        raw = self._morsel['expires']
        if not isinstance(raw, str) or not raw:
            return None
        try:
            expires = parsedate_to_datetime(raw)
        except (TypeError, ValueError):
            logger.debug(f'Cannot parse cookie expiry {raw}')
            return None
        # A date without a timezone is treated as UTC, as HTTP dates are
        return expires if expires.tzinfo else expires.replace(tzinfo=timezone.utc)

    def __repr__(self) -> str:
        if not self:
            return '<Cookie>'
        return f'<Cookie {self.name}={self.value!r} domain={self.domain!r} path={self.path!r}>'
