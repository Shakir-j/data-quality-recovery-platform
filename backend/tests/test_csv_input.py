import pytest

from app.csv_input import InvalidCSV, inspect_csv, spreadsheet_cell


def test_multiline_bom_and_string_fidelity():
    data = '\ufeffid,note\r\n001,"one, ""two""\r\nthree"\r\n2,\r\n'.encode()
    assert inspect_csv(data) == (["id", "note"], [["001", 'one, "two"\r\nthree'], ["2", ""]], 2)
    assert len(inspect_csv(b"a\n" + b"x\n" * 10)[1]) == 8


@pytest.mark.parametrize("data", [
    b"", b"  ", b"only,header", b"a\n\xff", b'a\n"oops', b'a\nab"cd', b'a\n"x"z',
    b"x,X\n1,2", b",z\n1,2", b"a\n\x00", b"a\n" + b"x" * 4097,
    b"a\n" + b"," * 64, b"a\n" + b"x\n" * 10001, b"a\n" + b"," * 32769,
    b"a" * (4 * 1024 * 1024 + 1),
])
def test_invalid_files(data):
    with pytest.raises(InvalidCSV):
        inspect_csv(data)


@pytest.mark.parametrize("value", ["=2+2", "  +1", "-10", "\t@x", "\nvalue", "＝X", "\ufeff \ufeff=cmd"])
def test_spreadsheet_guard(value):
    assert spreadsheet_cell(value) == "'" + value
