from services.history_import_context import extract_grn_token, grn_lookup_keys


def test_extract_grn_from_aviary_notes():
    notes = "GR-P-260901 · PO-P-260901 · Invoice INV-P-260901"
    assert extract_grn_token(notes) == "GR-P-260901"


def test_grn_lookup_keys_from_csv_id():
    keys = {k.lower() for k in grn_lookup_keys("GR-P-260901")}
    assert "gr-p-260901" in keys