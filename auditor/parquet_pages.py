"""Rows anywhere in a large Parquet row group, without fetching its whole column chunks.

hub_files reads a row group up to GROUP_BYTES throughout. A larger one (code_contests' train files are one
row group of 342 rows in 180 MB) is read here, one column (a leaf of the schema) at a time, cheapest first,
within `allowance` bytes for the group:

    whole      a column chunk up to WHOLE bytes is fetched whole, together with the other small ones
    by pages   a large one gives only its dictionary page and the data pages that hold the row. They are
               found with the file's page index (its offset index) if it has one; else by reading the page
               headers one after another and skipping the pages' contents. Where a page's header does not
               say how many rows start in it (a repeated column in v1 pages), the repetition levels at the
               start of the page are decompressed and counted
    left out   it would take more than the allowance, or more page headers than one call may read

pyarrow decodes what was fetched: it is shown the file as it would be if the column chunk held only
those pages, with its total_compressed_size in the footer changed to fit.
"""
import io
import re
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from typing import NamedTuple

import pyarrow as pa
import pyarrow.parquet as pq
import zstandard

WHOLE = 1024 * 1024  # bytes: a column chunk up to this size is read whole; a larger one by pages
HEAD = 4 * 1024  # bytes first read at the start of a page: its header, and the start of its contents
MOST_HEAD = 1024 * 1024  # a page header longer than this is not read
MOST_HEADERS = 100  # page headers read in one call, in all: each is a request
MOST_PLAIN = 64 * 1024 * 1024  # bytes a page may decompress to, where it must be decompressed whole
MOST_DEPTH = 32  # structs and lists within each other, in the footer or a page header
MOST_LEVEL_BYTES = 1024 * 1024  # of a page's repetition levels
MOST_LEVELS = 1 << 22  # values in a page whose repetition levels are counted
ARROW_ERRORS = (pa.ArrowException, OSError, ValueError, NotImplementedError, TypeError, IndexError, KeyError)
DATA_PAGE, INDEX_PAGE, DICTIONARY_PAGE, DATA_PAGE_V2 = 0, 1, 2, 3
PLAIN, OPTIONAL = 0, 1
UNCOMPRESSED, SNAPPY, GZIP, BROTLI, ZSTD, LZ4_RAW = 0, 1, 2, 4, 6, 7
RLE = 3


class Unreadable(Exception):
    """Why the rows cannot be read, in words for the auditor."""


class OverLimit(Exception):
    """Raised by `read` when the bytes asked for would pass a limit of the caller's. Says which."""


class _TooDear(Exception):
    """A column would take more than its allowance, or more page headers or time than are left. Says which."""


class Group(NamedTuple):
    """What a large row group gave: rows by index, and how its columns were read."""
    rows: dict  # index -> the row (a dict of columns), with the columns that could be read
    whole: list  # names of the columns read whole
    by_pages: dict  # name -> "the page index" or "page headers"
    left_out: dict  # name -> why it was not read


class Headers:
    """The page headers one call may still read, shared by all its files and row groups, and until when
    (time.monotonic()) it may read them: walking the pages of a large column takes a request for each."""

    def __init__(self, most=MOST_HEADERS, until=None):
        self.left, self._until, self._lock = most, until, threading.Lock()

    def take(self):
        with self._lock:
            if self.left <= 0:
                raise _TooDear("finding its pages would read more page headers than one request may")
            if self._until is not None and time.monotonic() > self._until:
                raise _TooDear("there was no time left to find its pages")
            self.left -= 1


def footer(raw):
    """The file's FileMetaData, from its raw bytes (as they stand before the file's last 8), for `rows`."""
    return _Footer(raw)


def rows(metadata, parsed, size, read, group, indices, allowance, headers):
    """A Group with rows `indices` of row group `group`. `parsed` is the file's `footer`; `read(start, length)`
    fetches bytes, within the hub's limits, and raises OverLimit when those would be passed."""
    meta = metadata.row_group(group)
    leaves = sorted(range(meta.num_columns), key=lambda leaf: meta.column(leaf).total_compressed_size)
    whole, spent = [], 0
    for leaf in leaves:
        cost = meta.column(leaf).total_compressed_size
        if cost > WHOLE or spent + cost > allowance:
            break
        whole.append(leaf)
        spent += cost
    found = {index: {} for index in indices}
    if whole:
        for index, value in _whole(metadata, size, read, group, whole, indices).items():
            _merge(found[index], value)
    by_pages, left_out = {}, {}
    for leaf in leaves[len(whole):]:
        name = _name(metadata, leaf)
        budget = _Budget(read, allowance - spent)
        try:
            got, how = _by_pages(metadata, parsed, size, budget, group, leaf, indices, headers)
        except (_TooDear, Unreadable, OverLimit) as error:
            left_out[name] = f"{meta.column(leaf).total_compressed_size} bytes in this row group; {error}"
            continue
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:  # pages not as Parquet says
            left_out[name] = f"its pages could not be read ({type(error).__name__})"
            continue
        finally:
            spent += budget.spent
        for index, value in got.items():
            _merge(found[index], value)
        by_pages[name] = how
    kind = pa.struct(list(metadata.schema.to_arrow_schema()))
    found = {index: _ordered(row, kind) for index, row in found.items()}
    return Group(found, [_name(metadata, leaf) for leaf in whole], by_pages, left_out)


def _name(metadata, leaf):
    """A column's path, without the parts Parquet adds for lists and maps."""
    return re.sub(r"\.(list\.(item|element)|key_value\.(key|value))(?=\.|$)", "", metadata.schema.column(leaf).path)


def _ordered(value, kind):
    """A row put together from its columns, its fields in the schema's order."""
    if isinstance(value, dict) and pa.types.is_struct(kind):
        fields = [kind.field(number) for number in range(kind.num_fields)]
        return {field.name: _ordered(value[field.name], field.type) for field in fields if field.name in value}
    return value


def _merge(into, value):
    """Puts the fields of `value` into `into`, both parts of one row read from different columns."""
    for key, item in value.items():
        into[key] = _merged(into[key], item) if key in into else item


def _merged(old, new):
    if isinstance(old, dict) and isinstance(new, dict):
        _merge(old, new)
        return old
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):  # a list of structs, say
        return [_merged(first, second) for first, second in zip(old, new)]
    return new if old is None else old


class _Budget:
    def __init__(self, read, most):
        self._read, self.left, self.spent = read, most, 0

    def __call__(self, start, length):
        if length > self.left:
            raise _TooDear("reading it would pass the bytes this tool reads for one row group")
        self.left -= length
        self.spent += length
        return self._read(start, length)


# Small columns, whole

def _whole(metadata, size, read, group, leaves, indices):
    meta = metadata.row_group(group)
    spans = sorted(_span(meta.column(leaf)) for leaf in leaves)
    merged = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:  # next to each other in the file: fetched together
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    with ThreadPoolExecutor(4) as pool:
        cache = dict(zip([start for start, _ in merged],
                         pool.map(lambda span: read(span[0], span[1] - span[0]), merged)))
    try:
        reader = pq.ParquetFile(File(size, read, cache), metadata=metadata, pre_buffer=False)
        table = reader.reader.read_row_group(group, column_indices=leaves, use_threads=False)
    except ARROW_ERRORS as error:
        raise Unreadable(f"row group {group} could not be read as Parquet ({type(error).__name__})") from error
    return {index: table.slice(index, 1).to_pylist()[0] for index in indices}


def _span(column):
    start = column.data_page_offset
    if column.dictionary_page_offset is not None and 0 < column.dictionary_page_offset < start:
        start = column.dictionary_page_offset
    return start, start + column.total_compressed_size


# Large columns, by pages

class _Page(NamedTuple):
    start: int
    length: int  # header and contents
    rows: int  # rows that start in it
    at_row: bool  # whether it starts where a row starts


def _by_pages(metadata, footer, size, read, group, leaf, indices, headers):
    """({index: the row's value of this column}, how its pages were found)."""
    column = metadata.row_group(group).column(leaf)
    chunk = footer.chunk(group, leaf)
    start, end = _span(column)
    if start < column.data_page_offset and column.data_page_offset - start > read.left:
        raise _TooDear("its dictionary page alone is more than is left of the bytes this tool reads for one row group")
    dictionary = None
    pages = None
    if 4 in chunk and 5 in chunk:  # the page index: where each page starts, and its first row
        how, pages = "the page index", _indexed(read, chunk[4].value, chunk[5].value, column,
                                                 metadata.row_group(group).num_rows, end)
        if pages and pages[0].start > start:
            dictionary = (start, pages[0].start - start)
    if pages is None:
        how = "page headers"
        level = metadata.schema.column(leaf).max_repetition_level
        dictionary, pages = _walk(read, start, end, chunk[3].value[4].value, level, max(indices), headers)
    got, head, fetched = {}, read(*dictionary) if dictionary else b"", {}
    for index in indices:
        first, last, skip = _locate(pages, index)
        chunk = head
        if not pages[first].at_row:  # pyarrow will not start within a row: give it a row to end
            chunk += _lead(footer, leaf, column, metadata.schema.column(leaf))
        span = (pages[first].start, pages[last].start + pages[last].length - pages[first].start)
        if span not in fetched:  # the pages are next to each other: one read
            fetched[span] = read(*span)
        chunk += fetched[span]
        got[index] = _decode(footer, size, group, leaf, start, chunk, skip)
    return got, how


def _locate(pages, index):
    """(the page in which row `index` starts, the page in which it ends, its place among the rows that pyarrow
    finds from the first of them on: a page that starts within a row gives the end of that row as a row)."""
    before = 0
    for first, page in enumerate(pages):
        if before + page.rows > index:
            break
        before += page.rows
    else:
        raise Unreadable(f"row {index} was not found in the column's pages")
    last = first
    if index + 1 >= before + pages[first].rows:  # the next row starts in a later page, if any
        last = next((number for number in range(first + 1, len(pages)) if pages[number].rows), len(pages))
        last -= 1 if last == len(pages) or pages[last].at_row else 0
    return first, last, index - before + (0 if pages[first].at_row else 1)


def _indexed(read, offset, length, column, num_rows, end):
    """The data pages, as the page index gives them; None if it does not give the pages of the column chunk
    as they are: one after another from its first data page to its end, their first rows rising from 0.
    (A page index that pointed elsewhere could show rows that no reader of the whole file would see.)"""
    if not 0 < length <= MOST_HEAD:
        return None
    try:
        index, _ = _struct(read(offset, length), 0)
        locations = [(item.value[1].value, item.value[2].value, item.value[3].value) for item in index[1].value]
    except (_Short, KeyError, IndexError, ValueError, AttributeError, TypeError):
        return None
    starts = [start for start, _, _ in locations[1:]] + [end]
    firsts = [first for _, _, first in locations] + [num_rows]
    if not locations or locations[0][0] != column.data_page_offset or firsts[0] != 0 or any(
            size <= 0 or start + size != following for (start, size, _), following in zip(locations, starts)) or any(
            not later > earlier for earlier, later in pairwise(firsts)):
        return None
    return [_Page(start, size, after - first, True) for (start, size, first), after in zip(locations, firsts[1:])]


def _walk(read, start, end, codec, level, last, headers):
    """(the dictionary page as (start, length), or None; the data pages up to where row `last` ends)."""
    dictionary, pages, rows, at = None, [], 0, start
    while at < end and rows <= last + 1:
        headers.take()
        data = read(at, min(HEAD, end - at))
        while True:
            try:
                header, length = _struct(data, 0)
                break
            except _Short:
                if len(data) >= min(MOST_HEAD, end - at):
                    raise Unreadable(f"a page header at byte {at} could not be read") from None
                data += read(at + len(data), min(len(data), end - at - len(data)))
        size = length + header[3].value
        kind = header[1].value
        if header[3].value < 0 or at + size > end:
            raise Unreadable(f"a page at byte {at} says it is longer than its column chunk, or shorter than nothing")
        if kind == DICTIONARY_PAGE:
            dictionary = (at, size)
        elif kind in (DATA_PAGE, DATA_PAGE_V2):
            pages.append(_data_page(read, at, data, length, header, codec, level))
            rows += pages[-1].rows
        elif kind != INDEX_PAGE:
            raise Unreadable(f"it has a page of a kind this tool does not know ({kind})")
        at += size
    return dictionary, pages


def _data_page(read, at, data, length, header, codec, level):
    size = length + header[3].value
    if header[1].value == DATA_PAGE_V2:  # starts where a row starts, and says how many do
        return _Page(at, size, header[8].value[3].value, True)
    page = header[5].value
    if level == 0:  # a value for each row
        return _Page(at, size, page[1].value, True)
    if page[4].value != RLE:
        raise Unreadable("its repetition levels are in an encoding this tool does not read")
    levels = _repetition(read, at, data, length, header, codec, level, page[1].value)
    return _Page(at, size, levels.count(0), levels[:1] == [0])


def _repetition(read, at, data, length, header, codec, level, count):
    """The repetition levels of a v1 data page, from the start of its contents."""
    compressed = header[3].value
    body = data[length:length + compressed]
    while True:
        plain = _start(codec, body, header[2].value, len(body) == compressed, 4)
        if len(plain) >= 4:
            need = 4 + int.from_bytes(plain[:4], "little")
            if need > min(header[2].value, MOST_LEVEL_BYTES) or count > MOST_LEVELS:
                raise Unreadable("a page's repetition levels are longer than this tool reads")
            plain = _start(codec, body, header[2].value, len(body) == compressed, need)
            if len(plain) >= need:
                return _levels(plain[4:need], level.bit_length(), count)
        if len(body) >= compressed:
            raise Unreadable("a page's repetition levels could not be read")
        body += read(at + length + len(body), min(max(len(body), HEAD), compressed - len(body)))


def _start(codec, body, plain_size, whole, most):
    """Up to `most` of the first bytes of a page's contents, decompressed from the first bytes of it, or from all
    of it (as some codecs need)."""
    try:
        if codec == UNCOMPRESSED:
            return body[:most]
        if codec == SNAPPY:
            return _snappy_start(body, most)
        if codec == GZIP:
            return zlib.decompressobj(47).decompress(body, most)
        if codec == ZSTD:
            reader, out = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(body)), bytearray()
            try:
                while len(out) < most and (piece := reader.read1(most - len(out))):
                    out += piece
            except zstandard.ZstdError:
                if not out:
                    raise
            return bytes(out)
        if codec in (BROTLI, LZ4_RAW):
            if not whole:
                return b""  # these are read whole
            if plain_size > MOST_PLAIN:
                raise Unreadable(f"a page is {plain_size} bytes decompressed, more than this tool decompresses")
            codec = pa.Codec({BROTLI: "brotli", LZ4_RAW: "lz4_raw"}[codec])
            return codec.decompress(body, plain_size).to_pybytes()[:most]
    except (zlib.error, zstandard.ZstdError, pa.ArrowException, ValueError) as error:
        raise Unreadable(f"a page could not be decompressed ({type(error).__name__})") from error
    raise Unreadable(f"its pages are compressed in a way this tool does not read (codec {codec})")


def _snappy_start(data, most):
    """Up to `most` bytes of a Snappy block, as far as its first bytes give them."""
    out = bytearray()
    try:
        _, at = _varint(data, 0)
        while at < len(data) and len(out) < most:
            tag = data[at]
            at += 1
            if tag & 3 == 0:
                length = tag >> 2
                if length >= 60:
                    extra = length - 59
                    length = int.from_bytes(_take(data, at, extra), "little")
                    at += extra
                out += data[at:at + length + 1]
                at += length + 1
                continue
            if tag & 3 == 1:
                length, offset = 4 + ((tag >> 2) & 7), ((tag >> 5) << 8) | _take(data, at, 1)[0]
                at += 1
            else:
                width = 2 if tag & 3 == 2 else 4
                length, offset = (tag >> 2) + 1, int.from_bytes(_take(data, at, width), "little")
                at += width
            if not 0 < offset <= len(out):
                raise ValueError("a Snappy copy reaches back before the start")
            for _ in range(length):
                out.append(out[-offset])
    except _Short:
        pass  # the bytes read end here
    return bytes(out[:most])


def _levels(data, width, count):
    """`count` levels in the RLE / bit-packed hybrid encoding, as far as `data` gives them."""
    out, at, mask = [], 0, (1 << width) - 1
    try:
        while len(out) < count:
            header, at = _varint(data, at)
            if header & 1:
                size = (header >> 1) * width
                packed = int.from_bytes(_take(data, at, size), "little")
                out += [(packed >> (number * width)) & mask for number in range((header >> 1) * 8)]
                at += size
            else:
                size = (width + 7) // 8
                out += [int.from_bytes(_take(data, at, size), "little")] * min(header >> 1, count - len(out))
                at += size
    except _Short as error:
        raise Unreadable("a page's repetition levels end too soon") from error
    return out[:count]


def _lead(footer, leaf, column, schema):
    """A data page of one row whose innermost value is null. Put before a page that starts within a row, it
    makes the end of that row (its further values, repetition level above 0) the end of a row pyarrow can read."""
    if footer.leaf(leaf).get(3, _Field(0, 0, 0)).value != OPTIONAL:
        raise Unreadable("its pages start within rows, and its values cannot be null, so they cannot be read apart")
    plain = b"".join(_run(value, width) for value, width in [
        (0, schema.max_repetition_level.bit_length()),
        (schema.max_definition_level - 1, schema.max_definition_level.bit_length())])
    body = _compress(column.compression, plain)
    return _compact({1: DATA_PAGE, 2: len(plain), 3: len(body), 5: {1: 1, 2: PLAIN, 3: RLE, 4: RLE}}) + body


def _run(value, width):
    """One value as a run of one, in the RLE / bit-packed hybrid encoding, with its length before it."""
    encoded = bytes([2]) + value.to_bytes((width + 7) // 8, "little")
    return len(encoded).to_bytes(4, "little") + encoded


def _compress(codec, plain):
    if codec == "UNCOMPRESSED":
        return plain
    try:
        return pa.Codec(codec.lower()).compress(plain).to_pybytes()
    except (pa.ArrowException, ValueError) as error:
        raise Unreadable(f"its pages are compressed in a way this tool does not read ({codec})") from error


def _decode(footer, size, group, leaf, start, chunk, skip):
    """Row `skip` of what pyarrow finds in the column chunk `chunk`, laid at `start`."""
    raw = footer.with_size(group, leaf, len(chunk))
    try:
        changed = pq.read_metadata(io.BytesIO(b"PAR1" + raw + len(raw).to_bytes(4, "little") + b"PAR1"))
        reader = pq.ParquetFile(File(size, _nothing, {start: chunk}), metadata=changed, pre_buffer=False)
        batch = next(reader.reader.iter_batches(skip + 1, [group], column_indices=[leaf], use_threads=False), None)
        if batch is None or batch.num_rows <= skip:
            raise Unreadable("the row was not in the pages read")
        return batch.slice(skip, 1).to_pylist()[0]
    except ARROW_ERRORS as error:
        raise Unreadable(f"pages of row group {group} could not be read as Parquet ({type(error).__name__})") from error


def _nothing(start, length):
    raise OSError("outside the pages fetched")


class File(io.RawIOBase):
    """A remote file as pyarrow wants one: each read a byte range, unless the bytes are already in `cache`."""

    def __init__(self, size, read, cache):
        self._size, self._read, self._cache, self._at = size, read, cache, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self._at

    def seek(self, offset, whence=io.SEEK_SET):
        self._at = {io.SEEK_SET: 0, io.SEEK_CUR: self._at, io.SEEK_END: self._size}[whence] + offset
        return self._at

    def readinto(self, buffer):
        length = max(0, min(len(buffer), self._size - self._at))
        if not length:
            return 0
        data = next((cached[self._at - start:self._at - start + length] for start, cached in self._cache.items()
                     if start <= self._at and self._at + length <= start + len(cached)), None)
        if data is None:
            data = self._read(self._at, length)
        buffer[:len(data)] = data
        self._at += len(data)
        return len(data)


# The footer, in Thrift's compact protocol

class _Short(Exception):
    """The bytes end before the value does."""


class _Field(NamedTuple):
    value: object  # a number, bytes, a dict of fields (a struct) or a list
    start: int
    end: int


class _Footer:
    def __init__(self, raw):
        self.raw, self._leaves = raw, None
        try:
            self._parsed, _ = _struct(raw, 0)
        except (_Short, ValueError) as error:
            raise Unreadable("its footer could not be read") from error

    def leaf(self, leaf):
        """The SchemaElement of a leaf: 3 is whether it is required, optional or repeated."""
        if self._leaves is None:
            self._leaves = [element.value for element in self._parsed[2].value if not element.value.get(5, _Field(0, 0, 0)).value]
        return self._leaves[leaf]

    def chunk(self, group, leaf):
        """The ColumnChunk's fields: 3 is its ColumnMetaData, 4 and 5 its page index."""
        return self._parsed[4].value[group].value[1].value[leaf].value

    def with_size(self, group, leaf, total_compressed_size):
        """The footer, with this column chunk said to be `total_compressed_size` bytes long."""
        field = self.chunk(group, leaf)[3].value[7]
        return self.raw[:field.start] + _padded(total_compressed_size, field.end - field.start) + self.raw[field.end:]


def _padded(number, length):
    """An i64 as a varint of exactly `length` bytes: a shorter one is padded with empty groups, as varints allow."""
    value = (number << 1) ^ (number >> 63)
    out = bytearray()
    for _ in range(length - 1):
        out.append(0x80 | (value & 0x7F))
        value >>= 7
    if value > 0x7F:
        raise ValueError("the number does not fit")
    out.append(value)
    return bytes(out)


def _compact(fields):
    """A Thrift struct in the compact protocol, of i32 fields and structs: {field id: number or dict}."""
    out, last = bytearray(), 0
    for number, value in sorted(fields.items()):
        if isinstance(value, dict):
            out.append(((number - last) << 4) | 12)
            out += _compact(value)
        else:
            out.append(((number - last) << 4) | 5)
            out += _varint_bytes((value << 1) ^ (value >> 31))
        last = number
    return bytes(out + b"\0")


def _varint_bytes(value):
    out = bytearray()
    while value > 0x7F:
        out.append(0x80 | (value & 0x7F))
        value >>= 7
    return bytes(out + bytes([value]))


def _take(data, at, length):
    if at + length > len(data):
        raise _Short
    return data[at:at + length]


def _varint(data, at):
    value = shift = 0
    while True:
        byte = _take(data, at, 1)[0]
        at += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, at
        shift += 7
        if shift > 70:
            raise ValueError("a varint is too long")


def _value(data, at, kind, depth=0):
    start = at
    if kind in (1, 2):  # a bool in a struct: its type is its value
        return _Field(kind == 1, at, at), at
    if kind == 3:
        return _Field(_take(data, at, 1)[0], start, at + 1), at + 1
    if kind in (4, 5, 6):
        number, at = _varint(data, at)
        return _Field((number >> 1) ^ -(number & 1), start, at), at
    if kind == 7:
        return _Field(_take(data, at, 8), start, at + 8), at + 8
    if kind == 8:
        length, at = _varint(data, at)
        return _Field(bytes(_take(data, at, length)), start, at + length), at + length
    if depth > MOST_DEPTH:
        raise ValueError("Thrift values nested too deep")
    if kind in (9, 10):
        head = _take(data, at, 1)[0]
        at += 1
        count, inner = head >> 4, head & 15
        if count == 15:
            count, at = _varint(data, at)
        if count > len(data) - at:  # each item takes a byte at least
            raise _Short
        items = []
        for _ in range(count):
            if inner in (1, 2):  # a bool in a list is one byte
                items.append(_Field(_take(data, at, 1)[0] == 1, at, at + 1))
                at += 1
            else:
                item, at = _value(data, at, inner, depth + 1)
                items.append(item)
        return _Field(items, start, at), at
    if kind == 11:
        count, at = _varint(data, at)
        if count > len(data) - at:
            raise _Short
        if count:
            kinds = _take(data, at, 1)[0]
            at += 1
            for _ in range(count):
                for inner in (kinds >> 4, kinds & 15):
                    if inner in (1, 2):  # a bool in a map is one byte
                        _take(data, at, 1)
                        at += 1
                    else:
                        _, at = _value(data, at, inner, depth + 1)
        return _Field({}, start, at), at
    if kind == 12:
        fields, end = _struct(data, at, depth + 1)
        return _Field(fields, start, end), end
    raise ValueError(f"unknown Thrift type {kind}")


def _struct(data, at, depth=0):
    """({field id: _Field}, where the struct ends)."""
    if depth > MOST_DEPTH:
        raise ValueError("Thrift structs nested too deep")
    fields, last = {}, 0
    while True:
        head = _take(data, at, 1)[0]
        at += 1
        if head == 0:
            return fields, at
        delta, kind = head >> 4, head & 15
        if delta:
            last += delta
        else:
            number, at = _varint(data, at)
            last = (number >> 1) ^ -(number & 1)
        fields[last], at = _value(data, at, kind, depth)
