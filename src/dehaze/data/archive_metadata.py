"""Read public split-ZIP central metadata without accessing missing segments."""

import struct
from pathlib import Path

from .storage import NAS_ROOT, verify_nas


def split_zip_directory(path: Path) -> list[dict]:
    """Read metadata only; cannot certify payload integrity until all CRCs pass.

    Supports normal and ZIP64 EOCD, when the complete central directory is present
    in the final part. Uses bounded reads and refuses unsupported cross-disk data.
    """
    if path.is_relative_to(NAS_ROOT):
        verify_nas(path)
    with path.open("rb") as handle:
        size = path.stat().st_size
        handle.seek(max(0, size - 65557))
        tail = handle.read()
        offset = tail.rfind(b"PK\x05\x06")
        if offset < 0:
            raise ValueError("ZIP end directory is absent")
        end = struct.unpack("<4sHHHHIIH", tail[offset : offset + 22])
        disk, directory_disk, entries, central_bytes, central_offset = (
            end[1],
            end[2],
            end[4],
            end[5],
            end[6],
        )
        if central_offset == 0xFFFFFFFF or central_bytes == 0xFFFFFFFF or entries == 0xFFFF:
            zip64_offset = tail.rfind(b"PK\x06\x06")
            if zip64_offset < 0:
                raise ValueError("ZIP64 end directory is absent from final part")
            end64 = struct.unpack("<4sQ2H2I4Q", tail[zip64_offset : zip64_offset + 56])
            disk, directory_disk, entries, central_bytes, central_offset = (
                end64[4],
                end64[5],
                end64[7],
                end64[8],
                end64[9],
            )
        if directory_disk != disk:
            raise ValueError("Central directory spans missing archive segments")
        if central_bytes > 64 * 1024 * 1024 or central_offset + central_bytes > size:
            raise ValueError("Invalid or excessive central directory range")
        handle.seek(central_offset)
        data = handle.read(central_bytes)
    rows, position = [], 0
    while position < len(data) and data[position : position + 4] == b"PK\x01\x02":
        fields = struct.unpack("<4s6H3I5H2I", data[position : position + 46])
        length, extra, comment = fields[10:13]
        encoding = "utf-8" if fields[3] & 0x800 else "cp437"
        name = data[position + 46 : position + 46 + length].decode(encoding)
        rows.append(
            {
                "filename": name,
                "crc32": f"{fields[7]:08x}",
                "compressed_bytes": fields[8],
                "uncompressed_bytes": fields[9],
                "disk_number": fields[13],
                "local_header_offset": fields[16],
            }
        )
        position += 46 + length + extra + comment
    if len(rows) != entries or position != central_bytes:
        raise ValueError("ZIP central directory count/size mismatch")
    return rows
