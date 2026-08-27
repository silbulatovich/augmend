import pytest

from tests.conftest import get_patients

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.asyncio
async def test_roster_is_scoped_to_the_logged_in_clinician(amara_client, singh_client):
    amara_patients = await get_patients(amara_client)
    singh_patients = await get_patients(singh_client)

    amara_ids = {p["id"] for p in amara_patients}
    singh_ids = {p["id"] for p in singh_patients}
    assert amara_ids.isdisjoint(singh_ids)
    assert len(amara_patients) == 34  # seeded count for amara
    assert len(singh_patients) == 6  # seeded count for singh


@pytest.mark.asyncio
async def test_cross_clinician_report_read_returns_404_not_403(amara_client, singh_client):
    singh_report_id = (await get_patients(singh_client))[0]["reportId"]

    owned = await singh_client.get(f"/api/reports/{singh_report_id}")
    assert owned.status_code == 200

    forbidden = await amara_client.get(f"/api/reports/{singh_report_id}")
    nonexistent = await amara_client.get("/api/reports/rep_does_not_exist")
    # Deliberately identical: a clinician probing report IDs can't tell
    # "not yours" from "doesn't exist".
    assert forbidden.status_code == nonexistent.status_code == 404
    assert forbidden.json() == nonexistent.json()


@pytest.mark.asyncio
async def test_cross_clinician_cannot_edit_or_signoff_report(amara_client, singh_client):
    singh_patient = (await get_patients(singh_client))[0]
    report_id = singh_patient["reportId"]

    edit = await amara_client.patch(f"/api/reports/{report_id}", json={"content": "tampered"})
    assert edit.status_code == 404

    signoff = await amara_client.post(f"/api/reports/{report_id}/signoff")
    assert signoff.status_code == 404

    # Confirm the rejected attempt mutated nothing.
    check = await singh_client.get(f"/api/reports/{report_id}")
    assert check.json()["status"] == "draft"


@pytest.mark.asyncio
async def test_cross_clinician_pdf_download_rejected(amara_client, singh_client):
    singh_patient = (await get_patients(singh_client, page_size=100))[0]
    report_id = singh_patient["reportId"]
    await singh_client.post(f"/api/reports/{report_id}/signoff")

    forbidden = await amara_client.get(f"/api/reports/{report_id}/pdf")
    assert forbidden.status_code == 404


@pytest.mark.asyncio
async def test_cross_clinician_cannot_add_addendum(amara_client, singh_client):
    singh_patient = (await get_patients(singh_client))[0]
    report_id = singh_patient["reportId"]
    await singh_client.post(f"/api/reports/{report_id}/signoff")

    resp = await amara_client.post(f"/api/reports/{report_id}/addenda", json={"text": "sneaky"})
    assert resp.status_code == 404
