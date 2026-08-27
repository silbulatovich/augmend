import pytest

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.asyncio
async def test_first_page_respects_page_size(amara_client):
    resp = await amara_client.get("/api/patients?page=1&pageSize=10")
    body = resp.json()
    assert len(body["items"]) == 10
    assert body["page"] == 1
    assert body["pageSize"] == 10
    assert body["total"] == 34
    assert body["totalPages"] == 4


@pytest.mark.asyncio
async def test_pages_partition_the_roster_without_overlap_or_gaps(amara_client):
    seen_ids: list[str] = []
    for page in range(1, 5):
        resp = await amara_client.get(f"/api/patients?page={page}&pageSize=10")
        seen_ids.extend(p["id"] for p in resp.json()["items"])
    assert len(seen_ids) == 34
    assert len(set(seen_ids)) == 34  # no duplicate seen across pages


@pytest.mark.asyncio
async def test_last_page_is_a_partial_page(amara_client):
    resp = await amara_client.get("/api/patients?page=4&pageSize=10")
    assert len(resp.json()["items"]) == 4


@pytest.mark.asyncio
async def test_page_past_the_end_returns_an_empty_list_not_an_error(amara_client):
    resp = await amara_client.get("/api/patients?page=99&pageSize=10")
    assert resp.status_code == 200
    assert resp.json()["items"] == []
    assert resp.json()["total"] == 34


@pytest.mark.asyncio
async def test_page_size_is_capped_and_page_cannot_be_zero(amara_client):
    too_big = await amara_client.get("/api/patients?page=1&pageSize=1000")
    assert too_big.status_code == 422

    zero_page = await amara_client.get("/api/patients?page=0&pageSize=10")
    assert zero_page.status_code == 422


@pytest.mark.asyncio
async def test_default_pagination_is_a_reasonable_page_size(amara_client):
    resp = await amara_client.get("/api/patients")
    body = resp.json()
    assert body["page"] == 1
    assert body["pageSize"] == 20
    assert len(body["items"]) == 20
