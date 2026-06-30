from mcp_db.text_encoding import decode_bytes, read_sql_file


def test_decode_utf16_le_bom():
    data = b"\xff\xfe" + "SELECT 1".encode("utf-16-le")
    assert decode_bytes(data) == "SELECT 1"


def test_decode_cp1251():
    text = decode_bytes("привет".encode("cp1251"))
    assert text == "привет"


def test_read_sql_file_auto(tmp_path):
    path = tmp_path / "sample.sql"
    path.write_bytes("SELECT 1".encode("cp1251"))
    assert read_sql_file(path) == "SELECT 1"
