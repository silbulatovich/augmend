import pytest

from tests.conftest import get_draft_patient, pdf_text

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.asyncio
async def test_pdf_unavailable_before_signoff(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    resp = await amara_client.get(f"/api/reports/{report_id}/pdf")
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_pdf_available_and_well_formed_after_signoff(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    await amara_client.post(f"/api/reports/{report_id}/signoff")

    resp = await amara_client.get(f"/api/reports/{report_id}/pdf")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.content.startswith(b"%PDF")


@pytest.mark.asyncio
async def test_pdf_reflects_content_at_signoff_time_not_later_edits(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    await amara_client.patch(
        f"/api/reports/{report_id}", json={"content": "Distinctive marker text.", "expectedVersion": 1}
    )
    await amara_client.post(f"/api/reports/{report_id}/signoff")

    pdf_bytes = (await amara_client.get(f"/api/reports/{report_id}/pdf")).content
    assert "Distinctive marker text." in pdf_text(pdf_bytes)
