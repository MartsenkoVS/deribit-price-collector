import json
from decimal import Decimal, InvalidOperation
from functools import partial

import aiohttp

from app.domain.prices import Ticker

_load_json = partial(json.loads, parse_float=Decimal, parse_constant=Decimal)
_RETRYABLE_RPC_CODES = frozenset({10028, 10040, 10066})


class DeribitError(Exception):
    """The requested observation could not be retrieved."""


class TransientDeribitError(DeribitError):
    """The request can be retried."""


class DeribitClient:
    def __init__(self, session: aiohttp.ClientSession, base_url: str) -> None:
        self._session = session
        self._url = f"{base_url.rstrip('/')}/api/v2/public/get_index_price"

    async def get_index_price(self, ticker: Ticker) -> Decimal:
        try:
            async with self._session.get(
                self._url, params={"index_name": ticker.value}, allow_redirects=False
            ) as response:
                response.raise_for_status()
                if response.status != 200:
                    raise DeribitError(f"Unexpected Deribit HTTP status {response.status}")
                payload = await response.json(loads=_load_json)
        except (
            aiohttp.ContentTypeError,
            ValueError,
            InvalidOperation,
            RecursionError,
        ) as error:
            raise DeribitError("Malformed JSON from Deribit") from error
        except aiohttp.ClientResponseError as error:
            if error.status == 429 or 500 <= error.status < 600:
                raise TransientDeribitError(f"Deribit HTTP {error.status}") from error
            raise DeribitError(f"Deribit HTTP {error.status}") from error
        except aiohttp.ClientSSLError as error:
            raise DeribitError("Deribit TLS verification failed") from error
        except (TimeoutError, aiohttp.ClientConnectionError, aiohttp.ClientPayloadError) as error:
            raise TransientDeribitError(
                f"Deribit transport failure ({type(error).__name__})"
            ) from error

        if not isinstance(payload, dict):
            raise DeribitError("Expected a Deribit response object")
        if "error" in payload:
            rpc_error = payload["error"]
            code = rpc_error.get("code") if isinstance(rpc_error, dict) else None
            if type(code) is not int:
                raise DeribitError("Malformed Deribit JSON-RPC error")
            if code in _RETRYABLE_RPC_CODES:
                raise TransientDeribitError(f"Deribit JSON-RPC error {code}")
            raise DeribitError(f"Deribit JSON-RPC error {code}")

        result = payload.get("result")
        raw_price = result.get("index_price") if isinstance(result, dict) else None
        if isinstance(raw_price, bool) or not isinstance(raw_price, (Decimal, int)):
            raise DeribitError("Missing or invalid Deribit index_price")
        price = Decimal(raw_price)
        if not price.is_finite() or price <= 0:
            raise DeribitError("Deribit index_price must be finite and positive")
        return price
