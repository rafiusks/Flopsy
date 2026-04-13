"""Tests for HuggingFaceSource.list_popular."""

from unittest.mock import MagicMock, patch


def test_list_popular_uses_trending_score_sort() -> None:
    from flopsy.sources import HuggingFaceSource

    src = HuggingFaceSource()
    fake_models = [MagicMock(id="a/x", tags=[], likes=1, downloads=1, siblings=[], card_data=None)]

    with patch.object(src.api, "list_models", return_value=fake_models) as mocked:
        src.list_popular(limit=20)

    args, kwargs = mocked.call_args
    assert kwargs.get("sort") == "trendingScore"
    assert kwargs.get("limit") == 20
    assert kwargs.get("pipeline_tag") == "text-to-image"


def test_list_popular_returns_remote_model_objects() -> None:
    from flopsy.sources import HuggingFaceSource, RemoteModel

    src = HuggingFaceSource()
    fake_models = [
        MagicMock(id="a/x", tags=[], likes=10, downloads=100, siblings=[], card_data=None),
        MagicMock(id="b/y", tags=[], likes=5, downloads=50, siblings=[], card_data=None),
    ]

    with patch.object(src.api, "list_models", return_value=fake_models):
        results = src.list_popular(limit=10)

    assert len(results) == 2
    assert all(isinstance(r, RemoteModel) for r in results)
    assert results[0].id == "a/x"


def test_list_popular_handles_api_failure_gracefully() -> None:
    from flopsy.sources import HuggingFaceSource

    src = HuggingFaceSource()
    with patch.object(src.api, "list_models", side_effect=RuntimeError("HF down")):
        results = src.list_popular(limit=10)

    assert results == []
