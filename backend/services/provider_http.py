import json
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ProviderAPIError(RuntimeError):
    pass


def _retry_delay(error, attempt):
    value = error.headers.get("Retry-After") if error.headers else None
    if value:
        try:
            return min(60.0, max(0.0, float(value)))
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(value)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                return min(60.0, max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds()))
            except (TypeError, ValueError, OverflowError):
                pass
    return min(30.0, float(2 ** attempt))


def request_json(
    url,
    headers,
    provider,
    method="GET",
    payload=None,
    timeout=30,
    opener=None,
    sleep=time.sleep,
    retryable=True,
):
    opener = opener or build_opener(NoRedirect()).open
    attempts = 4 if retryable else 1
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    for attempt in range(attempts):
        request = Request(url, data=data, headers=headers, method=method)
        try:
            with opener(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if error.code == 429 or 500 <= error.code < 600:
                if attempt + 1 < attempts:
                    sleep(_retry_delay(error, attempt))
                    continue
            if error.code == 401:
                raise ProviderAPIError(
                    f"{provider} authentication failed (HTTP 401)"
                ) from None
            if error.code == 403:
                raise ProviderAPIError(
                    f"{provider} access denied (HTTP 403)"
                ) from None
            raise ProviderAPIError(f"{provider} request failed (HTTP {error.code})") from None
        except (URLError, OSError):
            raise ProviderAPIError(f"{provider} request failed due to a network error") from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ProviderAPIError(f"{provider} returned invalid JSON") from None
    raise ProviderAPIError(f"{provider} request failed after retrying")


def get_json(url, headers, provider, timeout=30, opener=None, sleep=time.sleep):
    return request_json(
        url,
        headers,
        provider,
        timeout=timeout,
        opener=opener,
        sleep=sleep,
    )
