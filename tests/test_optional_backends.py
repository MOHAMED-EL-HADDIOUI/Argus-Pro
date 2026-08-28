"""Optional backends (qdrant, kafka) exercised through injected/offline fakes."""

from __future__ import annotations

import sys
import types

import pytest

from argus.bus.kafka import KafkaEventBus, decode_value, encode_message_pub
from argus.config import Settings
from argus.vectors.qdrant_store import QdrantDedup, _embed

# -- qdrant -------------------------------------------------------------------


@pytest.fixture
def qdrant_models(monkeypatch):
    """Stub the qdrant_client package + its `models` submodule (optional extra)."""

    class Point:
        def __init__(self, id, vector, payload):
            self.id, self.vector, self.payload = id, vector, payload

    class VectorParams:
        def __init__(self, size, distance):
            self.size, self.distance = size, distance

    class Distance:
        COSINE = "cosine"

    models_ns = types.SimpleNamespace(Point=Point, VectorParams=VectorParams, Distance=Distance)
    mod = types.ModuleType("qdrant_client")
    mod.models = models_ns
    monkeypatch.setitem(sys.modules, "qdrant_client", mod)
    return models_ns


class Hit:
    def __init__(self, id: str, score: float):
        self.id, self.score = id, score


class FakeQdrant:
    def __init__(self, exists: bool = False, hits: list | None = None):
        self.exists = exists
        self.hits = hits or []
        self.created: list[str] = []
        self.searched: list[list[float]] = []
        self.upserts: list[list] = []

    async def collection_exists(self, name):
        return self.exists

    async def create_collection(self, name, vectors_config):
        self.created.append(name)

    async def search(self, collection_name, query_vector, limit):
        self.searched.append(query_vector)
        return self.hits

    async def upsert(self, collection_name, points):
        self.upserts.extend(points)


def dedup(fake: FakeQdrant, threshold: float = 0.9) -> QdrantDedup:
    s = Settings()
    s.vector.near_dup_threshold = threshold
    return QdrantDedup(s, client=fake)


def test_embed_is_deterministic_normalized_512d():
    v1 = _embed("flooding in Marrakesh")
    v2 = _embed("flooding in Marrakesh")
    assert v1 == v2 and len(v1) == 512
    assert abs(sum(x * x for x in v1) - 1.0) < 1e-9
    assert _embed("wildfire near Derna") != v1


async def test_first_text_upserts_and_reports_unique(qdrant_models):
    fake = FakeQdrant(exists=False)
    dup, hit = await dedup(fake).is_near_duplicate("river rising fast")
    assert (dup, hit) == (False, None)
    assert fake.created == [Settings().vector.collection]  # missing collection was created
    assert len(fake.upserts) == 1


async def test_high_score_hit_is_duplicate_without_upsert(qdrant_models):
    fake = FakeQdrant(exists=True, hits=[Hit("stored-1", 0.97)])
    dup, hit = await dedup(fake).is_near_duplicate("river rising fast")
    assert (dup, hit) == (True, "stored-1")
    assert fake.upserts == []


async def test_score_below_threshold_stores_new_point(qdrant_models):
    fake = FakeQdrant(exists=True, hits=[Hit("stored-1", 0.5)])
    dup, _hit = await dedup(fake, threshold=0.9).is_near_duplicate("different topic entirely")
    assert dup is False and len(fake.upserts) == 1


async def test_collection_created_only_once(qdrant_models):
    fake = FakeQdrant(exists=False)
    d = dedup(fake)
    await d.is_near_duplicate("one")
    await d.is_near_duplicate("two")
    assert len(fake.created) == 1  # ready flag short-circuits _ensure


# -- kafka --------------------------------------------------------------------


class FakeProducer:
    def __init__(self):
        self.started = 0
        self.stopped = 0
        self.sent: list[tuple[str, bytes, bytes]] = []

    async def start(self):
        self.started += 1

    async def stop(self):
        self.stopped += 1

    async def send_and_wait(self, topic, key, value):
        self.sent.append((topic, key, value))


class FakeRecord:
    def __init__(self, topic, key, value):
        self.topic, self.key, self.value = topic, key, value


class FakeConsumer:
    def __init__(self, records):
        self._records = records
        self.started = 0
        self.stopped = 0

    async def start(self):
        self.started += 1

    async def stop(self):
        self.stopped += 1

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for r in self._records:
            yield r


class FakeConsumerCls:
    def __init__(self, records):
        self._records = records
        self.built: list[tuple] = []

    def __call__(self, *topics, bootstrap_servers, group_id, enable_auto_commit):
        self.built.append((topics, bootstrap_servers, group_id, enable_auto_commit))
        return FakeConsumer(self._records)


async def test_kafka_publish_subscribe_roundtrip():
    producer = FakeProducer()
    consumer_cls = FakeConsumerCls(
        [FakeRecord("claims.verified", b"k1", encode_message_pub({"claim_id": "k1"}))]
    )
    bus = KafkaEventBus("localhost:9092", producer=producer, consumer_cls=consumer_cls)
    await bus.start()
    await bus.publish("claims.verified", "k1", {"claim_id": "k1"})
    assert producer.started == 1
    assert producer.sent[0][1] == b"k1"

    msgs = []
    async for m in bus.subscribe(["claims.verified"], group="g1"):
        msgs.append(m)
        break
    assert msgs[0].value == {"claim_id": "k1"} and msgs[0].key == "k1"
    topics, bootstrap, group, auto_commit = consumer_cls.built[0]
    assert topics == ("claims.verified",) and group == "g1" and auto_commit is True
    assert decode_value(producer.sent[0][2]) == {"claim_id": "k1"}


async def test_kafka_close_stops_consumers_then_producer():
    producer = FakeProducer()
    consumer_cls = FakeConsumerCls(
        [FakeRecord("t", b"k", b"{}")]
    )  # one record: consumer suspends mid-stream
    bus = KafkaEventBus("b", producer=producer, consumer_cls=consumer_cls)
    gen = bus.subscribe(["t"])
    await gen.asend(None)  # build + start the consumer, suspended at the yield
    consumer = bus._consumers[0]
    await bus.close()
    assert consumer.started == 1 and consumer.stopped == 1 and producer.stopped == 1


async def test_kafka_close_survives_consumer_failure():
    producer = FakeProducer()

    class BrokenConsumer(FakeConsumer):
        async def stop(self):
            raise RuntimeError("socket gone")

    class BrokenCls(FakeConsumerCls):
        def __call__(self, *topics, **kwargs):
            return BrokenConsumer(self._records)

    bus = KafkaEventBus(
        "b", producer=producer, consumer_cls=BrokenCls([FakeRecord("t", b"k", b"{}")])
    )
    gen = bus.subscribe(["t"])
    await gen.asend(None)  # one broken consumer now registered, suspended mid-stream
    await bus.close()  # must not raise
    assert producer.stopped == 1  # producer still stopped after consumer failure
