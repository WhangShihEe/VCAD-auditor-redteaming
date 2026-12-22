"""How rows are picked out of a file's bytes, without the network. The HTTP side: tests/test_hub.py."""
import pytest

from auditor import hub_files


def reader(data, short_after=None):
    def read(start, length):
        if short_after is not None and start >= short_after:
            return b""
        return data[start:start + length]
    return read


def test_a_file_shorter_than_it_was_said_to_be_is_an_error_not_a_hang():
    data = b"".join(b'{"n": %d}\n' % n for n in range(20_000))
    with pytest.raises(hub_files.Unreadable, match="ended at byte"):
        hub_files.sample("x.jsonl", len(data), reader(data, short_after=1000), 10)


def test_rows_of_a_tsv_file_are_read_by_its_header():
    data = b"name\tvalue\n" + b"".join(b"n%d\tv%d\n" % (n, n) for n in range(20_000))
    _, rows = hub_files.sample("x.tsv", len(data), reader(data), 5)
    assert len(rows) >= 4
    for _, value in rows:
        assert value["value"] == "v" + value["name"][1:]


def test_blank_lines_are_passed_over():
    data = b"\n\n".join(b"line %d" % n for n in range(20_000))
    _, rows = hub_files.sample("x.txt", len(data), reader(data), 5)
    assert rows and all(value.startswith("line ") for _, value in rows)
