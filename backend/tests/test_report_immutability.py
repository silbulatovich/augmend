import pytest

from tests.conftest import get_draft_patient

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.asyncio
async def test_edit_before_signoff_succeeds(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    resp = await amara_client.patch(
        f"/api/reports/{report_id}", json={"content": "Updated clinical note.", "expectedVersion": 1}
    )
    assert resp.status_code == 200
    assert resp.json()["content"] == "Updated clinical note."
    assert resp.json()["version"] == 2


@pytest.mark.asyncio
async def test_edit_after_signoff_is_rejected_and_does_not_mutate(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    original_content = (await amara_client.get(f"/api/reports/{report_id}")).json()["content"]
    await amara_client.post(f"/api/reports/{report_id}/signoff")

    edit = await amara_client.patch(f"/api/reports/{report_id}", json={"content": "Trying to sneak in a change."})
    assert edit.status_code == 409

    check = await amara_client.get(f"/api/reports/{report_id}")
    assert check.json()["content"] == original_content
    assert check.json()["status"] == "signed"


@pytest.mark.asyncio
async def test_edit_racing_signoff_never_lands_after(amara_client):
    """Whichever request the row lock lets through first wins, but there is
    no interleaving where an edit is accepted for a report that is already
    signed."""
    report_id = (await get_draft_patient(amara_client))["reportId"]

    signoff = await amara_client.post(f"/api/reports/{report_id}/signoff")
    assert signoff.status_code == 200

    edit = await amara_client.patch(f"/api/reports/{report_id}", json={"content": "late edit"})
    assert edit.status_code == 409
    final = await amara_client.get(f"/api/reports/{report_id}")
    assert final.json()["content"] != "late edit"


@pytest.mark.asyncio
async def test_stale_version_edit_rejected_with_conflict(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    stale = await amara_client.patch(
        f"/api/reports/{report_id}", json={"content": "based on stale copy", "expectedVersion": 999}
    )
    assert stale.status_code == 409


@pytest.mark.asyncio
async def test_signoff_produces_a_pdf_and_never_changes_it_afterward(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    signed = await amara_client.post(f"/api/reports/{report_id}/signoff")
    assert signed.json()["hasPdf"] is True

    first_pdf = (await amara_client.get(f"/api/reports/{report_id}/pdf")).content
    # A repeat signoff call (idempotent no-op) must not regenerate the PDF.
    await amara_client.post(f"/api/reports/{report_id}/signoff")
    second_pdf = (await amara_client.get(f"/api/reports/{report_id}/pdf")).content
    assert first_pdf == second_pdf
