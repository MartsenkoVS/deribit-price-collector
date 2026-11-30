from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import aiohttp
import pytest

from app.domain.prices import Ticker
from app.integrations.deribit import DeribitClient, DeribitError, TransientDeribitError


@pytest.fixture
def transport():
    session = MagicMock(spec=aiohttp.ClientSession)
    response = MagicMock(spec=aiohttp.ClientResponse)
    response.status = 200
    session.get.return_value.__aenter__.return_value = response
    return session, response, DeribitClient(session, "https://exchange.example/")


def set_body(response, body: str) -> None:
    response.json.side_effect = lambda *, loads: loads(body)


async def test_reads_exact_index_price_and_sends_ticker(transport):
    session, response, client = transport
    set_body(
        response,
        '{"result":{"index_price":123456789012.12345678,"estimated_delivery_price":4321}}',
    )

    price = await client.get_index_price(Ticker.ETH_USD)

    assert isinstance(price, Decimal)
    assert price == Decimal("123456789012.12345678")
    session.get.assert_called_once_with(
        "https://exchange.example/api/v2/public/get_index_price",
        params={"index_name": "eth_usd"},
        allow_redirects=False,
    )
    response.raise_for_status.assert_called_once_with()


async def test_accepts_integer_price(transport):
    _, response, client = transport
    set_body(response, '{"result":{"index_price":1234}}')
    assert await client.get_index_price(Ticker.BTC_USD) == Decimal("1234")


@pytest.mark.parametrize(
    ("status", "error_type"),
    [
        (429, TransientDeribitError),
        (500, TransientDeribitError),
        (503, TransientDeribitError),
        (400, DeribitError),
        (404, DeribitError),
        (302, DeribitError),
    ],
)
async def test_http_status(transport, status, error_type):
    _, response, client = transport
    response.status = status
    if status >= 400:
        response.raise_for_status.side_effect = aiohttp.ClientResponseError(
            SimpleNamespace(real_url="https://exchange.example"), (), status=status
        )

    with pytest.raises(error_type, match=str(status)) as caught:
        await client.get_index_price(Ticker.BTC_USD)

    assert type(caught.value) is error_type
    response.json.assert_not_called()


@pytest.mark.parametrize(
    ("code", "error_type"),
    [(10020, DeribitError), (10028, TransientDeribitError), (10040, TransientDeribitError)],
)
async def test_rpc_error_even_with_http_200(transport, code, error_type):
    _, response, client = transport
    set_body(response, f'{{"error":{{"code":{code}}},"result":{{"index_price":1000}}}}')

    with pytest.raises(error_type, match=f"JSON-RPC error {code}") as caught:
        await client.get_index_price(Ticker.BTC_USD)

    assert type(caught.value) is error_type


@pytest.mark.parametrize("transport_error", [TimeoutError, aiohttp.ClientConnectionError])
async def test_transport_failure_is_retryable(transport, transport_error):
    session, _, client = transport
    session.get.return_value.__aenter__.side_effect = transport_error

    with pytest.raises(TransientDeribitError, match="transport failure"):
        await client.get_index_price(Ticker.BTC_USD)


@pytest.mark.parametrize(
    "body",
    [
        "invalid JSON",
        "[]",
        '{"error":{}}',
        '{"result":[]}',
        '{"result":{"estimated_delivery_price":1000}}',
        '{"result":{"index_price":"1234"}}',
        '{"result":{"index_price":true}}',
        '{"result":{"index_price":null}}',
        '{"result":{"index_price":-1}}',
        '{"result":{"index_price":0}}',
        '{"result":{"index_price":NaN}}',
        '{"result":{"index_price":Infinity}}',
    ],
)
async def test_invalid_response_is_permanent(transport, body):
    _, response, client = transport
    set_body(response, body)

    with pytest.raises(DeribitError) as caught:
        await client.get_index_price(Ticker.BTC_USD)

    assert type(caught.value) is DeribitError
