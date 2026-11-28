from __future__ import annotations

import uuid
from datetime import datetime, timezone

from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchValue

from .config import FieldMapping


class ChunkStore:
    def __init__(
        self,
        url: str,
        collection: str,
        field_mapping: FieldMapping,
        ontology_id: str,
        api_key: str | None = None,
        client: QdrantClient | None = None,
    ):
        self.client = client or QdrantClient(url=url, api_key=api_key)
        self.collection = collection
        self.fm = field_mapping
        # Each ontology has its own status fields, so several ontologies can be built from the
        # same collection, each with its own progress.
        self.ontology_id = ontology_id
        self.status_field = f"olaf_status_{ontology_id}"
        self.processed_at_field = f"olaf_processed_at_{ontology_id}"
        # Filter / delete paths are quoted: Qdrant reads an unquoted '.' (allowed in ids) as nesting.
        self._status_key = f'"{self.status_field}"'
        self._processed_at_key = f'"{self.processed_at_field}"'

    def for_collection(self, collection: str, field_mapping: FieldMapping | None = None) -> "ChunkStore":
        """A store on another collection of the same Qdrant instance, sharing the client."""
        if not self.client.collection_exists(collection):
            raise ValueError(f"Qdrant collection not found: {collection!r}")
        return ChunkStore("", collection, field_mapping or self.fm, self.ontology_id, client=self.client)

    def for_ontology(self, ontology_id: str) -> "ChunkStore":
        """The same collection, tracking the processing status of another ontology."""
        return ChunkStore("", self.collection, self.fm, ontology_id, client=self.client)

    def _to_dict(self, point) -> dict:
        p = point.payload or {}
        text = p.get(self.fm.text, "")
        return {
            "id": str(point.id),
            "doc_id": p.get(self.fm.doc_id, ""),
            "chunk_index": p.get(self.fm.chunk_index, 0),
            "text_preview": text[:200] + ("…" if len(text) > 200 else ""),
            "text_length": len(text),
            "status": p.get(self.status_field, "pending"),
            "processed_at": p.get(self.processed_at_field),
        }

    def _parse_id(self, chunk_id: str) -> int | str:
        try:
            return int(chunk_id)
        except ValueError:
            return chunk_id

    def _canonical_id(self, chunk_id: str | int) -> str:
        """The id as Qdrant returns it ("007" → "7", uppercase / unhyphenated UUID →
        lowercase hyphenated), to match requested ids with retrieved points."""
        parsed = self._parse_id(str(chunk_id))
        if isinstance(parsed, int):
            return str(parsed)
        try:
            return str(uuid.UUID(parsed))
        except ValueError:
            return parsed

    def list_chunks(
        self,
        doc_id: str | None = None,
        status: str | None = None,
        limit: int = 20,
        offset: int | None = None,
    ) -> list[dict]:
        must: list = []
        must_not: list = []
        if doc_id:
            must.append(FieldCondition(key=self.fm.doc_id, match=MatchValue(value=doc_id)))
        if status and status != "all":
            if status == "pending":
                must_not.append(FieldCondition(key=self._status_key, match=MatchValue(value="processed")))
            else:
                must.append(FieldCondition(key=self._status_key, match=MatchValue(value=status)))

        scroll_filter = Filter(must=must if must else None, must_not=must_not if must_not else None)
        points, _ = self.client.scroll(
            collection_name=self.collection,
            scroll_filter=scroll_filter if (must or must_not) else None,
            limit=limit,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        return [self._to_dict(p) for p in points]

    def get_chunk(self, chunk_id: str) -> dict | None:
        results = self.client.retrieve(
            collection_name=self.collection,
            ids=[self._parse_id(chunk_id)],
            with_payload=True,
            with_vectors=False,
        )
        if not results:
            return None
        p = results[0].payload or {}
        text = p.get(self.fm.text, "")
        return {
            "id": str(results[0].id),
            "doc_id": p.get(self.fm.doc_id, ""),
            "chunk_index": p.get(self.fm.chunk_index, 0),
            "text": text,
            "status": p.get(self.status_field, "pending"),
            "processed_at": p.get(self.processed_at_field),
        }

    def get_chunks_batch(self, chunk_ids: list[str]) -> list[dict]:
        parsed = [self._parse_id(cid) for cid in chunk_ids]
        results = self.client.retrieve(
            collection_name=self.collection,
            ids=parsed,
            with_payload=True,
            with_vectors=False,
        )
        by_id = {self._canonical_id(p.id): p for p in results}
        output = []
        for cid in chunk_ids:
            point = by_id.get(self._canonical_id(cid))
            if point is None:
                output.append({"id": cid, "error": "not found"})
            else:
                p = point.payload or {}
                text = p.get(self.fm.text, "")
                output.append({
                    "id": str(point.id),
                    "doc_id": p.get(self.fm.doc_id, ""),
                    "chunk_index": p.get(self.fm.chunk_index, 0),
                    "text": text,
                    "status": p.get(self.status_field, "pending"),
                })
        return output

    def mark_processed(self, chunk_id: str) -> bool:
        try:
            self.client.set_payload(
                collection_name=self.collection,
                payload={
                    self.status_field: "processed",
                    self.processed_at_field: datetime.now(timezone.utc).isoformat(),
                },
                points=[self._parse_id(chunk_id)],
            )
            return True
        except Exception:
            return False

    def reset_processed(self, doc_id: str | None = None) -> int:
        """Remove this ontology's status fields from processed chunks (all, or one document's) so
        they are pending again. Other payload fields are untouched. Returns the reset count."""
        must = [FieldCondition(key=self._status_key, match=MatchValue(value="processed"))]
        if doc_id:
            must.append(FieldCondition(key=self.fm.doc_id, match=MatchValue(value=doc_id)))
        processed = Filter(must=must)
        count = self.client.count(collection_name=self.collection, count_filter=processed).count
        if count:
            self.client.delete_payload(
                collection_name=self.collection,
                keys=[self._status_key, self._processed_at_key],
                points=processed,
            )
        return count

    def count_total(self) -> int:
        return self.client.count(collection_name=self.collection).count

    def count_processed(self) -> int:
        return self.client.count(
            collection_name=self.collection,
            count_filter=Filter(must=[
                FieldCondition(key=self._status_key, match=MatchValue(value="processed"))
            ]),
        ).count
