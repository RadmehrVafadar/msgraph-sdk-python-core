import os
from unittest.mock import AsyncMock, patch, Mock

import pytest
from azure.identity import ClientSecretCredential
from kiota_authentication_azure.azure_identity_authentication_provider\
     import AzureIdentityAuthenticationProvider
from kiota_http.httpx_request_adapter import HttpxRequestAdapter
from dotenv import load_dotenv

from msgraph_core.tasks.page_iterator import PageIterator  # pylint: disable=import-error, no-name-in-module
from msgraph_core.models.page_result import PageResult  # pylint: disable=no-name-in-module, import-error


@pytest.fixture
def first_page_data():
    return {
        "@odata.context":
        "https://graph.microsoft.com/v1.0/$metadata#users",
        "@odata.next_link":
        "https://graph.microsoft.com/v1.0/users?skip=2&page=10",
        "value": [
            {
                "businessPhones": [],
                "displayName": "Conf Room Adams 1",
                "givenName": None,
                "jobTitle": None,
                "mail": "Adams@contoso.com",
                "mobilePhone": None,
                "officeLocation": None,
                "preferredLanguage": None,
                "surname": None,
                "userPrincipalName": "Adams@contoso.com",
                "id": "6ea91a8d-e32e-41a1-b7bd-d2d185eed0e0"
            }, {
                "businessPhones": ["425-555-0100"],
                "displayName": "MOD Administrator 1",
                "givenName": "MOD",
                "jobTitle": None,
                "mail": None,
                "mobilePhone": "425-555-0101",
                "officeLocation": None,
                "preferredLanguage": "en-US",
                "surname": "Administrator",
                "userPrincipalName": "admin@contoso.com",
                "id": "4562bcc8-c436-4f95-b7c0-4f8ce89dca5e"
            }
        ]
    }


@pytest.fixture
def second_page_data():
    return {
        "@odata.context":
        "https://graph.microsoft.com/v1.0/$metadata#users",
        "value": [
            {
                "businessPhones": [],
                "displayName": "Conf Room Adams 2",
                "givenName": None,
                "jobTitle": None,
                "mail": "Adams@contoso.com",
                "mobilePhone": None,
                "officeLocation": None,
                "preferredLanguage": None,
                "surname": None,
                "userPrincipalName": "Adams@contoso.com",
                "id": "6ea91a8d-e32e-41a1-b7bd-d2d185eed0e0"
            }, {
                "businessPhones": ["425-555-0100"],
                "displayName": "MOD Administrator 2",
                "givenName": "MOD",
                "jobTitle": None,
                "mail": None,
                "mobilePhone": "425-555-0101",
                "officeLocation": None,
                "preferredLanguage": "en-US",
                "surname": "Administrator",
                "userPrincipalName": "admin@contoso.com",
                "id": "4562bcc8-c436-4f95-b7c0-4f8ce89dca5e"
            }
        ]
    }


credential = Mock()
auth_provider = Mock()
request_adapter = Mock()


def test_convert_to_page(first_page_data):  # pylint: disable=redefined-outer-name

    page_iterator = PageIterator(first_page_data, request_adapter)
    first_page = page_iterator.convert_to_page(first_page_data)
    first_page.value = first_page_data['value']
    first_page.odata_next_link = first_page_data['@odata.next_link']
    assert isinstance(first_page, PageResult)
    assert first_page_data['value'] == first_page.value
    assert first_page_data['@odata.next_link'] == first_page.odata_next_link


@pytest.mark.asyncio
async def test_iterate():
    # Mock the next method to return None after the first call
    with patch.object(PageIterator, 'next', new_callable=AsyncMock) as mock_next:
        mock_next.side_effect = [True, None]

        with patch.object(PageIterator, 'enumerate', return_value=True) as mock_enumerate:
            page_iterator = PageIterator(first_page_data, request_adapter)
            await page_iterator.iterate(lambda _: True)
            assert mock_next.call_count == 2
            assert mock_enumerate.call_count == 2


@pytest.mark.asyncio
async def test_resume_across_pages():
    second = 'https://example.org/page/2'
    third = 'https://example.org/page/3'
    adapter = Mock()
    pages = [PageResult(odata_next_link=third, value=[2, 3]), PageResult(value=[4, 5])]
    adapter.send_async = AsyncMock(side_effect=pages)
    iterator = PageIterator(PageResult(odata_next_link=second, value=[1]), adapter)
    seen = []

    def visit(item):
        seen.append(item)
        return False

    for item, link in enumerate([second, third, third, None, None], start=1):
        await iterator.iterate(visit)
        assert seen == list(range(1, item + 1))
        assert iterator.next_link == link
        assert iterator.has_next == (item < 5)
    assert adapter.send_async.await_count == 2


@pytest.mark.asyncio
async def test_resume_after_fetch_failure_does_not_replay_items():
    first = PageResult(odata_next_link='https://example.org/page/2', value=[1, 2])
    adapter = Mock()
    adapter.send_async = AsyncMock(side_effect=[TimeoutError(), PageResult(value=[3, 4])])
    iterator = PageIterator(first, adapter)
    seen = []

    def visit(item):
        seen.append(item)
        return True

    with pytest.raises(TimeoutError):
        await iterator.iterate(visit)
    await iterator.iterate(visit)
    await iterator.iterate(visit)

    assert seen == [1, 2, 3, 4]
    assert not iterator.has_next
    assert adapter.send_async.await_count == 2


@pytest.mark.asyncio
async def test_iterate_follows_next_link_on_empty_page():
    first = PageResult(odata_next_link='https://example.org/page/2', value=[])
    adapter = Mock()
    adapter.send_async = AsyncMock(return_value=PageResult(value=[1]))
    iterator = PageIterator(first, adapter)
    seen = []

    await iterator.iterate(lambda item: seen.append(item) or True)

    assert seen == [1]
    assert not iterator.has_next
    adapter.send_async.assert_awaited_once()
