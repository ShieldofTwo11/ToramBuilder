import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.sharing import decode_share_code, encode_share_code


PAYLOAD = {
    "format": "toram-build-share", "version": 1, "share_id": "K7M2X-9Q4TD",
    "build": {"name": "Magic cannon 🪄", "notes": "Unicode and line one\nline two",
              "available_skill_points": 120, "available_stat_points": 100,
              "stat_allocations": {"INT": 80, "DEX": 20}},
    "skills": [{"id": 1, "tree_key": "Magic_Skill", "name": "Magic: Magic Cannon", "level": 10}],
}


def test_share_code_roundtrip_is_self_contained_and_deterministic():
    code = encode_share_code(PAYLOAD)
    assert code.startswith("TBS1.")
    assert code == encode_share_code(PAYLOAD)
    assert decode_share_code(code) == PAYLOAD


def test_share_code_allows_whitespace_from_wrapping():
    code = encode_share_code(PAYLOAD)
    wrapped = "\n".join(code[i:i + 47] for i in range(0, len(code), 47))
    assert decode_share_code(wrapped) == PAYLOAD


def test_share_code_detects_damage_and_wrong_format():
    code = encode_share_code(PAYLOAD)
    replacement = "0" if code[-1] != "0" else "1"
    with pytest.raises(ValueError, match="checksum"):
        decode_share_code(code[:-1] + replacement)
    with pytest.raises(ValueError, match="expected TBS1"):
        decode_share_code("not a build")
    with pytest.raises(ValueError, match="incomplete"):
        decode_share_code("TBS1.abc")
