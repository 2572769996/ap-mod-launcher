from ap_modding import unitycn


def test_bundle_trailing_payload_is_preserved_when_rebuilt():
    trailer = b"client-specific tail\x00\xff" * 113
    template = unitycn.Bundle(
        signature=b"UnityFS",
        version=8,
        player=b"5.x.x",
        engine=b"2022.3.62f3",
        flags=0x400,
        cn_blob=bytes(70),
        blocks=[unitycn.Block(1, 1, 0)],
        nodes=[],
        raw_blocks=[b"x"],
        trailing=trailer,
    )

    rebuilt = unitycn.build(template, cipher=None, files=[("CAB-test", 0, b"new payload")])
    parsed = unitycn.parse(rebuilt)

    assert parsed.trailing == trailer
    assert rebuilt.endswith(trailer)
    assert parsed.nodes[0].path == "CAB-test"

