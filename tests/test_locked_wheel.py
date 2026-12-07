import pytest

from scripts.download_locked_wheel import validate_part


def test_exact_range_required_not_whole_file_response():
    validate_part("HTTP/2 206\r\nContent-Range: bytes 10-19/100\r\n", 10, 10, 19, 100)
    with pytest.raises(ValueError, match="exact byte range"):
        validate_part("HTTP/2 200\r\n", 100, 10, 19, 100)
    with pytest.raises(ValueError, match="exact byte range"):
        validate_part("Content-Range: bytes 0-9/100\r\n", 10, 10, 19, 100)
    with pytest.raises(ValueError, match="length"):
        validate_part("Content-Range: bytes 10-19/100\r\n", 9, 10, 19, 100)
