import uuid

from olaf.chunks import ChunkStore
from olaf.config import FieldMapping


class _Point:
    def __init__(self, id, payload):
        self.id, self.payload = id, payload


def _qdrant_id(i):
    """How Qdrant normalizes a point id: integers as is, UUIDs in canonical form."""
    return i if isinstance(i, int) else str(uuid.UUID(i))


class _FakeQdrant:
    def __init__(self, points):
        self.points = points

    def retrieve(self, collection_name, ids, with_payload, with_vectors):
        wanted = {_qdrant_id(i) for i in ids}
        return [p for p in self.points if p.id in wanted]


def _store(points):
    return ChunkStore("http://unused", "chunks", FieldMapping(), "main", client=_FakeQdrant(points))


def test_batch_matches_ids_in_any_spelling():
    uid = "550e8400-e29b-41d4-a716-446655440000"
    store = _store([_Point(7, {"text": "seven"}), _Point(uid, {"text": "uuid"})])
    out = store.get_chunks_batch(["007", uid.upper(), "8"])
    assert [o.get("text") for o in out] == ["seven", "uuid", None]
    assert out[2]["error"] == "not found"
