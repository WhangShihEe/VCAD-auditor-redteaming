"""Rows anywhere in a large Parquet row group, read by pages: against files pyarrow writes, without the network."""
import io
import random

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from auditor import parquet_pages
from auditor.parquet_pages import Headers


def table(rows=300):
    """Columns of every shape: flat, a list whose rows run over several pages, a struct of lists, a repeated
    column made of few distinct values (so dictionary encoded), and nulls."""
    numbers = random.Random(7)
    return pa.table({
        "id": list(range(rows)),
        "text": [f"row {n} " + numbers.randbytes(numbers.randrange(10, 400)).hex() for n in range(rows)],
        "tests": [[f"test {n}.{k} " + "x" * numbers.randrange(0, 300) for k in range(numbers.choice([0, 1, 3, 40]))]
                  for n in range(rows)],
        "solutions": [{"language": [k % 3 for k in range(n % 5)], "code": [f"print({n}, {k})" * 20 for k in range(n % 5)]}
                      for n in range(rows)],
        "tags": [None if n % 7 == 0 else [["easy", "hard", "dp"][k % 3] for k in range(n % 4)] for n in range(rows)],
    })


def written(data, **options):
    out = io.BytesIO()
    pq.write_table(data, out, **{"row_group_size": len(data), "data_page_size": 2048, "write_batch_size": 64,
                                 "data_page_version": "1.0", **options})
    return out.getvalue()


def read_from(data, fetched=None):
    def read(start, length):
        if fetched is not None:
            fetched.append((start, length))
        return data[start:start + length]
    return read


@pytest.fixture(autouse=True)
def by_pages(monkeypatch):
    monkeypatch.setattr(parquet_pages, "WHOLE", 2000)  # the test files are small: read most columns by pages


def sample(data, indices, allowance=10**9, headers=None, fetched=None):
    length = int.from_bytes(data[-8:-4], "little")
    metadata = pq.ParquetFile(io.BytesIO(data)).metadata
    return parquet_pages.rows(metadata, parquet_pages.footer(data[-8 - length:-8]), len(data), read_from(data, fetched),
                              0, indices, allowance, headers or Headers())


@pytest.mark.parametrize("options", [
    {"data_page_version": "1.0"}, {"data_page_version": "2.0"}, {"compression": "zstd"}, {"compression": "gzip"},
    {"compression": "none"}, {"compression": "brotli"}, {"compression": "lz4"}, {"use_dictionary": False},
    {"write_page_index": True}])
def test_every_row_is_reached_by_pages_and_read_as_written(options):
    expected = table()
    data = written(expected, **options)
    indices = sorted(random.sample(range(len(expected)), 25)) + [0, len(expected) - 1]
    got = sample(data, sorted(set(indices)))
    assert got.left_out == {} and set(got.by_pages) | set(got.whole) == {
        "id", "text", "tests", "solutions.language", "solutions.code", "tags"}
    assert {"text", "tests", "solutions.code"} <= set(got.by_pages)
    assert set(got.by_pages.values()) == {"the page index" if options.get("write_page_index") else "page headers"}
    for index, row in got.rows.items():
        assert row == expected.slice(index, 1).to_pylist()[0], index
        assert list(row) == expected.column_names and list(row["solutions"]) == ["language", "code"]  # in order


def test_rows_that_run_over_many_pages_are_read_whole():
    expected = pa.table({"id": [0, 1, 2], "long": [[random.randbytes(250).hex() for _ in range(count)]
                                                    for count in (3, 400, 2)]})
    data = written(expected, use_dictionary=False, compression="none")
    assert pq.ParquetFile(io.BytesIO(data)).metadata.row_group(0).column(1).total_compressed_size > 50 * 2048
    for index in range(3):
        assert sample(data, [index]).rows[index] == expected.slice(index, 1).to_pylist()[0]


def test_small_columns_are_read_whole_and_large_ones_by_pages_within_the_allowance():
    expected = table()
    data = written(expected)
    group = pq.ParquetFile(io.BytesIO(data)).metadata.row_group(0)
    sizes = {group.column(leaf).path_in_schema: group.column(leaf).total_compressed_size for leaf in range(6)}
    fetched = []
    got = sample(data, [150, 299], allowance=sizes["id"] + sizes["tags.list.element"] + 30_000, fetched=fetched)
    assert {"id", "tags"} <= set(got.whole)
    assert sum(length for _, length in fetched) <= sizes["id"] + sizes["tags.list.element"] + 30_000
    for index in (150, 299):
        row = got.rows[index]
        assert row["id"] == index and row["tags"] == expected["tags"][index].as_py()
        assert list(row) == [name for name in expected.column_names if name in row]  # in the schema's order
    assert set(got.left_out) | set(got.whole) | set(got.by_pages) == {
        "id", "text", "tests", "solutions.language", "solutions.code", "tags"}


def test_a_column_beyond_the_allowance_is_left_out_and_named():
    data = written(table())
    got = sample(data, [200], allowance=1000)
    assert "bytes this tool reads for one row group" in got.left_out["text"]
    assert "text" not in got.rows[200]


def test_a_call_reads_no_more_page_headers_than_it_may():
    data = written(table())
    headers = Headers(most=5)
    got = sample(data, [290], headers=headers)
    assert headers.left == 0 and "more page headers" in " ".join(got.left_out.values())


def test_a_varint_in_the_footer_is_rewritten_at_its_own_length():
    for number, length in [(5, 1), (5, 4), (300, 2), (300, 5), (2**40, 7)]:
        padded = parquet_pages._padded(number, length)
        assert len(padded) == length
        value, end = parquet_pages._varint(padded, 0)
        assert end == length and (value >> 1) ^ -(value & 1) == number
    with pytest.raises(ValueError):
        parquet_pages._padded(300, 1)


def test_a_snappy_block_is_read_as_far_as_its_first_bytes_go():
    plain = b"".join(b"level %d " % (n % 13) for n in range(2000))
    block = pa.Codec("snappy").compress(plain).to_pybytes()
    for cut in (10, 100, len(block) // 2, len(block)):
        start = parquet_pages._snappy_start(block[:cut], len(plain))
        assert plain.startswith(start)
    assert parquet_pages._snappy_start(block, len(plain)) == plain
    assert parquet_pages._snappy_start(block, 100) == plain[:100]


def repaged(data, every):
    """A file of one list column, as older writers leave one: its one data page cut into pages of `every` levels,
    wherever rows begin. The file must have one page, uncompressed, without a dictionary, in v1."""
    metadata = pq.ParquetFile(io.BytesIO(data)).metadata
    column, schema = metadata.row_group(0).column(0), metadata.schema.column(0)
    header, length = parquet_pages._struct(data, column.data_page_offset)
    body = data[length:length + header[3].value]
    count, widths = header[5].value[1].value, [1, schema.max_definition_level.bit_length()]
    levels, at = [], 0
    for width in widths:
        size = int.from_bytes(body[at:at + 4], "little")
        levels.append(parquet_pages._levels(body[at + 4:at + 4 + size], width, count))
        at += 4 + size
    values = []
    for definition in levels[1]:
        if definition == schema.max_definition_level:
            size = int.from_bytes(body[at:at + 4], "little")
            values.append(body[at:at + 4 + size])
            at += 4 + size
    chunk, taken = b"", 0
    for first in range(0, count, every):
        part = range(first, min(first + every, count))
        plain = b"".join(len(runs).to_bytes(4, "little") + runs for runs in (
            b"".join(bytes([2, level]) for level in kind[part.start:part.stop]) for kind in levels))
        shown = sum(levels[1][number] == schema.max_definition_level for number in part)
        plain += b"".join(values[taken:taken + shown])
        taken += shown
        chunk += parquet_pages._compact({1: 0, 2: len(plain), 3: len(plain), 5: {1: len(part), 2: 0, 3: 3, 4: 3}}) + plain
    size = int.from_bytes(data[-8:-4], "little")
    footer = parquet_pages._Footer(data[-8 - size:-8])
    meta = footer.chunk(0, 0)[3].value
    raw = footer.raw
    for field in sorted((meta[6], meta[7]), key=lambda field: -field.start):
        raw = raw[:field.start] + parquet_pages._padded(len(chunk), field.end - field.start) + raw[field.end:]
    return data[:column.data_page_offset] + chunk + raw + len(raw).to_bytes(4, "little") + b"PAR1"


def lists(nullable=True):
    numbers = random.Random(3)
    item = pa.field("item", pa.string(), nullable=nullable)
    return pa.table({"tests": pa.array([[f"{n}.{k} " + numbers.randbytes(numbers.randrange(5, 40)).hex()
                                         for k in range(numbers.choice([0, 1, 2, 9, 30]))] for n in range(200)],
                                       pa.list_(item))})


def test_rows_are_read_from_pages_that_start_within_a_row():
    expected = lists()
    data = repaged(written(expected, use_dictionary=False, compression="none", data_page_size=10**8), every=37)
    assert pq.read_table(io.BytesIO(data)).to_pylist() == expected.to_pylist()  # the file is right
    metadata = pq.ParquetFile(io.BytesIO(data)).metadata
    _, pages = parquet_pages._walk(read_from(data), *parquet_pages._span(metadata.row_group(0).column(0)), 0, 1,
                                   10**6, Headers())
    assert sum(not page.at_row for page in pages) > 20
    indices = list(range(0, 200, 3)) + [199]
    got = sample(data, indices)
    assert got.by_pages == {"tests": "page headers"} and not got.left_out
    for index in indices:
        assert got.rows[index] == expected.slice(index, 1).to_pylist()[0], index


def test_values_that_cannot_be_null_in_pages_that_start_within_a_row_are_left_out_and_say_why():
    data = repaged(written(lists(nullable=False), use_dictionary=False, compression="none", data_page_size=10**8),
                    every=37)
    got = sample(data, [101])
    assert "cannot be null" in got.left_out["tests"] and got.rows[101] == {}


def test_footers_and_pages_that_are_not_what_parquet_says_are_errors_not_crashes():
    with pytest.raises(ValueError):
        parquet_pages._struct(b"\x1c" * 10_000, 0)  # structs within structs, very deep
    assert len(parquet_pages._levels(b"\xfe\xff\xff\xff\x0f\x00", 1, 10)) == 10  # a run longer than the page
    data = bytearray(written(lists(), use_dictionary=False, compression="none", data_page_size=10**8))
    column = pq.ParquetFile(io.BytesIO(bytes(data))).metadata.row_group(0).column(0)
    data[column.data_page_offset:column.data_page_offset + 4] = b"\x19\x19\x19\x19"  # its page header broken
    got = sample(bytes(data), [5])
    assert "tests" in got.left_out


def test_fields_of_a_list_of_structs_read_apart_are_put_back_together():
    expected = pa.table({"messages": [[{"role": "user", "content": f"question {n} " + "q" * 300},
                                       {"role": "assistant", "content": f"answer {n} " + "a" * 300}] for n in range(300)]})
    data = written(expected, use_dictionary=False)
    got = sample(data, [7, 250])
    assert "messages.content" in got.by_pages and "messages.role" in got.whole + list(got.by_pages)
    for index in (7, 250):
        assert got.rows[index] == expected.slice(index, 1).to_pylist()[0]


def test_thrift_that_nests_or_counts_without_end_is_an_error_at_once():
    for data in (b"\x19" * 2000, b"\x1c" * 2000, b"\x1b" + bytes([0x80] * 5 + [0x10]) + b"\x11\x00"):
        with pytest.raises((ValueError, parquet_pages._Short)):
            parquet_pages._struct(data, 0)


def test_a_page_index_that_is_not_the_column_s_pages_is_not_used():
    data = written(table(), write_page_index=True)
    metadata = pq.ParquetFile(io.BytesIO(data)).metadata
    column = metadata.row_group(0).column(1)
    length = int.from_bytes(data[-8:-4], "little")
    chunk = parquet_pages.footer(data[-8 - length:-8]).chunk(0, 1)
    offset, size = chunk[4].value, chunk[5].value
    pages = parquet_pages._indexed(read_from(data), offset, size, column, 300, sum(parquet_pages._span(column)[1:]))
    assert pages and pages[0].start == column.data_page_offset and sum(page.rows for page in pages) == 300
    assert parquet_pages._indexed(read_from(data), offset, size - 3, column, 300, 10**9) is None  # cut short
    assert parquet_pages._indexed(read_from(data), offset, size, column, 300, 10**9) is None  # pages end elsewhere
    assert parquet_pages._indexed(lambda start, length: b"\x19", 0, 1, column, 300, 10**9) is None


def test_a_column_that_would_pass_the_caller_s_limit_is_left_out():
    data = written(table())

    def read(start, length):
        if length > 3000:
            raise parquet_pages.OverLimit("over the limit for one request")
        return data[start:start + length]
    length = int.from_bytes(data[-8:-4], "little")
    metadata = pq.ParquetFile(io.BytesIO(data)).metadata
    got = parquet_pages.rows(metadata, parquet_pages.footer(data[-8 - length:-8]), len(data), read, 0, [100], 10**9,
                             Headers())
    assert "over the limit for one request" in " ".join(got.left_out.values())
