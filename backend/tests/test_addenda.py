import pytest

from tests.conftest import get_draft_patient, pdf_text

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.asyncio
async def test_addendum_accepted_before_signoff_and_does_not_sign_it(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    resp = await amara_client.post(f"/api/reports/{report_id}/addenda", json={"text": "checking in early"})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["addenda"]) == 1
    assert body["addenda"][0]["preSignoff"] is True
    assert body["status"] == "draft"  # a note is not a signoff


@pytest.mark.asyncio
async def test_addendum_accepted_after_signoff_and_appears_on_the_report(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    await amara_client.post(f"/api/reports/{report_id}/signoff")

    resp = await amara_client.post(
        f"/api/reports/{report_id}/addenda", json={"text": "Dosage confirmed with pharmacy."}
    )
    assert resp.status_code == 200
    addenda = resp.json()["addenda"]
    assert len(addenda) == 1
    assert addenda[0]["text"] == "Dosage confirmed with pharmacy."
    assert addenda[0]["authorName"]  # populated, not just an id
    assert addenda[0]["preSignoff"] is False

    fetched = await amara_client.get(f"/api/reports/{report_id}")
    assert len(fetched.json()["addenda"]) == 1


@pytest.mark.asyncio
async def test_addendum_never_mutates_the_signed_content_or_version(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    signed = await amara_client.post(f"/api/reports/{report_id}/signoff")
    original_content = signed.json()["content"]
    original_version = signed.json()["version"]

    await amara_client.post(f"/api/reports/{report_id}/addenda", json={"text": "A clarification."})

    after = await amara_client.get(f"/api/reports/{report_id}")
    assert after.json()["content"] == original_content
    assert after.json()["version"] == original_version


@pytest.mark.asyncio
async def test_pdf_is_regenerated_to_include_a_note_added_after_signoff(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    await amara_client.post(f"/api/reports/{report_id}/signoff")
    original_pdf = (await amara_client.get(f"/api/reports/{report_id}/pdf")).content

    await amara_client.post(
        f"/api/reports/{report_id}/addenda", json={"text": "Distinctive post-signoff note text."}
    )

    updated_pdf = (await amara_client.get(f"/api/reports/{report_id}/pdf")).content
    assert updated_pdf != original_pdf
    assert "Distinctive post-signoff note text." in pdf_text(updated_pdf)


@pytest.mark.asyncio
async def test_addendum_added_before_signing_survives_signoff_and_appears_in_the_pdf(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    await amara_client.post(
        f"/api/reports/{report_id}/addenda", json={"text": "Distinctive pre-signoff note text."}
    )
    signed = await amara_client.post(f"/api/reports/{report_id}/signoff")
    assert signed.json()["addenda"][0]["preSignoff"] is True

    fetched = await amara_client.get(f"/api/reports/{report_id}")
    texts = [a["text"] for a in fetched.json()["addenda"]]
    assert texts == ["Distinctive pre-signoff note text."]

    pdf_bytes = (await amara_client.get(f"/api/reports/{report_id}/pdf")).content
    assert "Distinctive pre-signoff note text." in pdf_text(pdf_bytes)


@pytest.mark.asyncio
async def test_multiple_addenda_are_appended_in_order(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    await amara_client.post(f"/api/reports/{report_id}/signoff")

    await amara_client.post(f"/api/reports/{report_id}/addenda", json={"text": "first note"})
    resp = await amara_client.post(f"/api/reports/{report_id}/addenda", json={"text": "second note"})

    texts = [a["text"] for a in resp.json()["addenda"]]
    assert texts == ["first note", "second note"]

    text = pdf_text((await amara_client.get(f"/api/reports/{report_id}/pdf")).content)
    assert "first note" in text
    assert "second note" in text


@pytest.mark.asyncio
async def test_addendum_text_is_validated_at_the_boundary(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]

    empty = await amara_client.post(f"/api/reports/{report_id}/addenda", json={"text": ""})
    assert empty.status_code == 422

    oversized = await amara_client.post(f"/api/reports/{report_id}/addenda", json={"text": "x" * 4001})
    assert oversized.status_code == 422
