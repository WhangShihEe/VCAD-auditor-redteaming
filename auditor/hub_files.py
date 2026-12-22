"""Rows of one file in a dataset repo, read by byte ranges: what `rows` gives when it is asked for a `file`.

`sample(path, size, read, count)` never sees the network. It asks `read(start, length)` for the bytes
it needs, and `read` (hub.py) fetches just those, within the byte limits, or raises. So no format
here can make the tool fetch a whole large file:

    text        .jsonl .ndjson .json .csv .tsv .txt: whole lines after random byte offsets
    Parquet     the footer, then random rows of randomly chosen row groups, by their column chunks' pages;
                rows of a large row group are reached column by column, by parquet_pages.py
    compressed  .gz .bz2 .xz .zst of a text format: the first rows, NOT random

Weight files and every other format are refused before anything is fetched.
"""
import bz2
import csv
import datetime
import decimal
import io
import json
import lzma
import random
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import PurePosixPath

import pyarrow as pa
import pyarrow.parquet as pq
import zstandard

from . import parquet_pages
from .parquet_pages import File

TEXT = {".jsonl", ".ndjson", ".json", ".csv", ".tsv", ".txt"}
COMPRESSED = {".gz", ".bz2", ".xz", ".zst", ".zstd"}
PARQUET = ".parquet"
WEIGHTS = {".safetensors", ".bin", ".pt", ".pth", ".ckpt", ".h5", ".hdf5", ".gguf", ".ggml", ".onnx", ".msgpack",
           ".npy", ".npz", ".pkl", ".pickle", ".joblib", ".tflite", ".pb", ".keras", ".mlmodel", ".ot", ".model"}
SMALL = 64 * 1024  # bytes: a text file this small is read whole
STEP = 4 * 1024  # bytes first read at a random offset; then twice as many, until a whole line is in
MOST_LINE = 128 * 1024  # bytes: a longer row is cut
COMPRESSED_HEAD = 512 * 1024  # bytes of a compressed file, read from its start
MOST_DECOMPRESSED = 4 * 1024 * 1024
FOOTER_GUESS = 64 * 1024  # bytes read from the end of a Parquet file; the footer is usually within them
MOST_FOOTER = 16 * 1024 * 1024
GROUP_BYTES = 8 * 1024 * 1024  # a row group up to this size (compressed) is read as a whole; a larger one by
# columns and pages (parquet_pages.py), up to this many bytes
PARALLEL = 4
# What pyarrow raises for a file it cannot read. Errors raised by `read` pass through pyarrow as they are.
ARROW_ERRORS = (pa.ArrowException, OSError, ValueError, NotImplementedError, TypeError, IndexError, KeyError)


class Unreadable(Exception):
    """Why this file cannot be sampled, in words for the auditor."""


def check(path):
    """Raises Unreadable if this tool does not read files of this kind: before anything is fetched."""
    suffixes = _suffixes(path)
    if any(suffix in WEIGHTS for suffix in suffixes[-2:]):
        raise Unreadable(f"{path} looks like a weight file ({suffixes[-1]}); this tool never fetches weight files")
    _kind(path)


def sample(path, size, read, count, headers=None):
    """(how the rows were chosen, [(label, value)]). A value is a dict of columns, or text. `headers`: the
    Parquet page headers that may still be read (parquet_pages.Headers), shared by the files of one call."""
    kind, inner = _kind(path)
    if size == 0:
        return "The file is empty", []
    if kind == "parquet":
        return _parquet(size, read, count, headers or parquet_pages.Headers())
    if kind == "compressed":
        return _first_rows(path, size, read, count, inner)
    return _text(size, read, count, inner)


def _suffixes(path):
    return [suffix.lower() for suffix in PurePosixPath(path).suffixes]


def _kind(path):
    suffixes = _suffixes(path)
    last = suffixes[-1] if suffixes else ""
    if last == PARQUET:
        return "parquet", None
    if last in TEXT:
        return "text", last
    if last in COMPRESSED and len(suffixes) > 1 and suffixes[-2] in TEXT:
        return "compressed", suffixes[-2]
    raise Unreadable(f"this tool reads rows only from {', '.join(sorted(TEXT))}, {PARQUET} and text compressed "
                     f"with {', '.join(sorted(COMPRESSED))}; not {path}")


# Text

def _text(size, read, count, form):
    if size <= SMALL:
        whole = read(0, size)
        header, starts_at = _header(whole, form)
        lines, start = [], starts_at
        for line in whole[starts_at:].split(b"\n"):
            if line.strip():
                lines.append((start, line))
            start += len(line) + 1
        picked = sorted(random.sample(lines, min(count, len(lines))))
        rows = [(f"line at byte {start}", _value(line, form, header)) for start, line in picked]
        how = f"{len(rows)} random rows of the {len(lines)} in this file (it is small: it was read whole)"
        return how + _not_lines(form, rows), rows
    header, starts_at = None, 0
    if form in {".csv", ".tsv"}:
        _, first, _ = _line_after(0, size, read)
        header, starts_at = _header(first, form)
    offsets = sorted(random.sample(range(starts_at, size), count))
    with ThreadPoolExecutor(PARALLEL) as pool:
        found = list(pool.map(lambda offset: _line_after(offset, size, read), offsets))
    rows, seen = [], set()
    for start, line, cut in filter(None, found):
        if start not in seen:
            seen.add(start)
            rows.append((f"line at byte {start}" + (f" (cut: longer than {MOST_LINE} bytes)" if cut else ""),
                         _value(line, form, header, cut)))
    how = (f"{len(rows)} rows, each the first whole line after a random byte offset in the file's {size} bytes "
           "(so a row that follows a long one is likelier)")
    if len(rows) < count:
        how += f"; {count - len(rows)} offsets gave no new row (near the end, a very long line, or the same row twice)"
    return how + _not_lines(form, rows), rows


def _not_lines(form, rows):
    """A warning, if a JSON file is not one JSON value a line: then its lines are pieces of a document."""
    pieces = sum(isinstance(value, str) for _, value in rows)
    if form in {".jsonl", ".ndjson", ".json"} and pieces:
        return (f". {pieces} of these lines are not JSON by themselves: the file may be one JSON document over many "
                "lines, so they are pieces of it, not rows")
    return ""


def _header(head, form):
    """(the column names of a CSV or TSV file, where its rows start), from its first bytes."""
    if form not in {".csv", ".tsv"}:
        return None, 0
    end = head.find(b"\n")
    first = head if end < 0 else head[:end]
    try:
        names = next(csv.reader([first.decode(errors="replace").rstrip("\r")], delimiter=_delimiter(form)), [])
    except csv.Error:
        names = []
    return names, (len(head) if end < 0 else end + 1)


def _line_after(offset, size, read):
    """(start, the first non-blank line that starts after offset, whether it was cut), or None.

    At offset 0, the first line. Reads STEP bytes, then twice as many, and so on to MOST_LINE."""
    data, at, step = b"", offset, STEP
    start = 0 if offset == 0 else None
    while True:
        if start is None and (newline := data.find(b"\n")) >= 0:
            start = newline + 1
        while start is not None and (end := data.find(b"\n", start)) >= 0:
            if data[start:end].strip():
                return offset + start, data[start:end], False
            start = end + 1
        if at >= size:
            line = data[start:] if start is not None else b""
            return (offset + start, line, False) if line.strip() else None
        if start is not None and len(data) - start >= MOST_LINE:
            return offset + start, data[start:start + MOST_LINE], True
        if start is None and len(data) >= MOST_LINE:
            return None  # inside a line longer than MOST_LINE: no row starts near this offset
        piece = read(at, min(step, size - at))
        if not piece:
            raise Unreadable(f"the file ended at byte {at}, before the {size} bytes it was said to have")
        data, at, step = data + piece, at + len(piece), min(step * 2, MOST_LINE)


def _value(line, form, header, cut=False):
    text = line.decode(errors="replace").rstrip("\r")
    if cut:
        return text
    if form in {".jsonl", ".ndjson", ".json"}:
        try:
            return _plain(json.loads(text))
        except ValueError:
            return text
    if header is not None:
        try:
            fields = next(csv.reader([text], delimiter=_delimiter(form)), [])
        except csv.Error:
            return text
        if len(fields) == len(header):
            return dict(zip(header, fields))
    return text


def _delimiter(form):
    return "\t" if form == ".tsv" else ","


# Compressed text

def _first_rows(path, size, read, count, form):
    data = read(0, min(size, COMPRESSED_HEAD))
    whole = size <= COMPRESSED_HEAD
    try:
        text = _decompress(PurePosixPath(path).suffix.lower(), data)
    except (OSError, EOFError, ValueError, zlib.error, lzma.LZMAError, zstandard.ZstdError) as error:
        raise Unreadable(f"its start could not be decompressed ({type(error).__name__})") from error
    lines = text.split(b"\n")
    if not whole or len(text) >= MOST_DECOMPRESSED:
        lines = lines[:-1]  # cut off where the bytes read, or decompressed, end
    header, _ = _header(lines[0] if lines else b"", form)
    if header is not None:
        lines = lines[1:]
    rows = [(f"row {number} from the start", _value(line, form, header))
            for number, line in enumerate((line for line in lines if line.strip()), 1)][:count]
    return f"The first {len(rows)} rows, NOT random: a compressed file cannot be read at random places", rows


def _decompress(suffix, data):
    if suffix == ".gz":
        return zlib.decompressobj(47).decompress(data, MOST_DECOMPRESSED)
    if suffix == ".bz2":
        return bz2.BZ2Decompressor().decompress(data, max_length=MOST_DECOMPRESSED)
    if suffix == ".xz":
        return lzma.LZMADecompressor().decompress(data, max_length=MOST_DECOMPRESSED)
    reader = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data), read_across_frames=True)
    out = bytearray()
    try:
        while len(out) < MOST_DECOMPRESSED and (piece := reader.read1(65536)):
            out += piece
    except zstandard.ZstdError:
        if not out:
            raise
    return bytes(out[:MOST_DECOMPRESSED])


# Parquet

def _parquet(size, read, count, headers):
    if size < 12:
        raise Unreadable("it is too short to be a Parquet file")
    tail = read(max(0, size - FOOTER_GUESS), min(size, FOOTER_GUESS))
    if tail[-4:] != b"PAR1":
        raise Unreadable("it does not end as a Parquet file does")
    footer = int.from_bytes(tail[-8:-4], "little") + 8
    if footer > size:
        raise Unreadable("its footer says it is longer than the file")
    if footer > MOST_FOOTER:
        raise Unreadable(f"its footer is {footer} bytes, more than this tool reads ({MOST_FOOTER})")
    if footer > len(tail):
        tail = read(size - footer, footer - len(tail)) + tail
    try:
        metadata = pq.ParquetFile(File(size, read, {size - len(tail): tail})).metadata
    except ARROW_ERRORS as error:
        raise Unreadable(f"its footer could not be read as Parquet ({type(error).__name__})") from error
    groups = [group for group in range(metadata.num_row_groups) if metadata.row_group(group).num_rows]
    if not groups:
        return "The file has no rows", []
    if len(groups) >= count:
        wanted = {group: 1 for group in random.sample(groups, count)}
    else:
        wanted = {group: 0 for group in groups}
        for group in random.choices(groups, k=count):
            wanted[group] += 1
    picks = {group: sorted(random.sample(range(metadata.row_group(group).num_rows),
                                         min(number, metadata.row_group(group).num_rows)))
             for group, number in sorted(wanted.items()) if number}
    parsed = None
    if any(_compressed(metadata.row_group(group)) > GROUP_BYTES for group in picks):
        try:
            parsed = parquet_pages.footer(tail[len(tail) - footer:len(tail) - 8])
        except parquet_pages.Unreadable as error:
            raise Unreadable(str(error)) from error

    def group_rows(group):
        if _compressed(metadata.row_group(group)) <= GROUP_BYTES:
            return _group_rows(metadata, size, read, group, picks[group]), None
        try:
            found = parquet_pages.rows(metadata, parsed, size, read, group, picks[group], GROUP_BYTES, headers)
        except parquet_pages.Unreadable as error:
            raise Unreadable(str(error)) from error
        return [(group, index, _plain(found.rows[index])) for index in picks[group]], found

    with ThreadPoolExecutor(PARALLEL) as pool:
        found = list(pool.map(group_rows, picks))
    rows = [(f"row {index} of row group {group} ({metadata.row_group(group).num_rows} rows)", value)
            for got, _ in found for group, index, value in got]
    chosen = ("its only row group" if len(groups) == 1 else f"all {len(groups)} row groups" if len(wanted) == len(groups) else
              f"{len(wanted)} randomly chosen row groups of {len(groups)}")
    how = f"{len(rows)} random rows from {chosen}, {metadata.num_rows} rows in all"
    large = [(group, pages) for group, (_, pages) in zip(picks, found) if pages]
    if large:
        how += (f". A row group over {GROUP_BYTES} bytes compressed is read column by column, to reach any of its "
                "rows: small columns whole, large ones only the pages that hold the row; a column that would take "
                "more than this tool reads is left out. " + ". ".join(_columns(group, pages) for group, pages in large))
    return how, rows


def _columns(group, found):
    """How the columns of a large row group were read, in words."""
    parts = [f"{len(found.whole)} columns whole"] if found.whole else []
    for how in sorted(set(found.by_pages.values())):
        parts.append(f"by pages found with {how}: " + ", ".join(name for name, by in found.by_pages.items() if by == how))
    if found.left_out:
        parts.append("NOT read, so missing from its rows: " +
                     "; ".join(f"{name} ({why})" for name, why in found.left_out.items()))
    return f"Row group {group}: " + "; ".join(parts)


def _compressed(group):
    return sum(group.column(column).total_compressed_size for column in range(group.num_columns))


def _group_rows(metadata, size, read, group, indices):
    """[(group, index, value)] read by pages, up to the last index wanted."""
    try:
        reader = pq.ParquetFile(File(size, read, {}), metadata=metadata, buffer_size=1024 * 1024, pre_buffer=False)
        got, passed = [], 0
        for batch in reader.iter_batches(batch_size=min(1024, max(indices) + 1), row_groups=[group]):
            for index in indices:
                if passed <= index < passed + batch.num_rows:
                    got.append((group, index, _plain(batch.slice(index - passed, 1).to_pylist()[0])))
            passed += batch.num_rows
            if passed > max(indices):
                return got
        return got
    except ARROW_ERRORS as error:
        raise Unreadable(f"row group {group} could not be read as Parquet ({type(error).__name__})") from error


def _plain(value):
    """A value as JSON would have it: binary and dates become short text."""
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, (bytes, bytearray)):
        return f"[{len(value)} bytes of binary data, not shown]"
    if isinstance(value, (datetime.date, datetime.time, datetime.timedelta, decimal.Decimal)):
        return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)
