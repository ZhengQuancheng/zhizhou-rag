import pytest

from app.embedder import CompatibleEmbedder


def test_compatible_embedder_omits_optional_dimensions_by_default():
    embedder = CompatibleEmbedder(
        id="fixed-dimension-model",
        dimensions=3,
        base_url="https://embedding.example.com/v1/embeddings",
    )

    payload = embedder._payload("hello")

    assert embedder.endpoint == "https://embedding.example.com/v1/embeddings"
    assert payload == {
        "model": "fixed-dimension-model",
        "input": "hello",
        "encoding_format": "float",
    }


def test_compatible_embedder_can_send_dimensions():
    embedder = CompatibleEmbedder(
        id="variable-dimension-model",
        dimensions=3,
        base_url="https://embedding.example.com/v1/embeddings",
        send_dimensions=True,
    )

    assert embedder._payload(["one", "two"])["dimensions"] == 3


def test_compatible_embedder_parses_indexed_openai_response():
    embedder = CompatibleEmbedder(
        id="embedding-model",
        dimensions=2,
        base_url="https://embedding.example.com/v1/embeddings",
    )

    vectors, usage = embedder._parse_response(
        {
            "data": [
                {"index": 1, "embedding": [0.3, 0.4]},
                {"index": 0, "embedding": [0.1, 0.2]},
            ],
            "usage": {"total_tokens": 4},
        },
        expected_count=2,
    )

    assert vectors == [[0.1, 0.2], [0.3, 0.4]]
    assert usage == {"total_tokens": 4}


def test_compatible_embedder_rejects_wrong_dimension():
    embedder = CompatibleEmbedder(
        id="embedding-model",
        dimensions=3,
        base_url="https://embedding.example.com/v1/embeddings",
    )

    with pytest.raises(RuntimeError, match="预期 3 维向量"):
        embedder._parse_response(
            {"data": [{"index": 0, "embedding": [0.1, 0.2]}]},
            expected_count=1,
        )
