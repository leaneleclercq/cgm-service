"""Tests de la publication Pub/Sub et de POST /poll (module 5)."""

import asyncio
import json
from unittest.mock import MagicMock, patch

import pytest
import respx
from fastapi.testclient import TestClient
from httpx import Response

import main
from main import app, publish_glucose_reading, settings


def fake_publisher():
    """Faux publisher : publish() renvoie un future dont le résultat est un ID de message."""
    publisher = MagicMock()
    future = MagicMock()
    future.result.return_value = "test-message-id"
    publisher.publish.return_value = future
    return publisher


def test_publish_glucose_reading():
    """publish_glucose_reading publie la mesure en JSON sur glucose-readings."""
    with patch("main.publisher", fake_publisher()) as mock_publisher:
        reading = {
            "patient_id": "test-patient",
            "glucose_level": 120.0,
            "sensor_id": "CGM-001",
            "source": "cgm",
            "timestamp": "2026-11-27T10:00:00+00:00",
        }
        result = asyncio.run(publish_glucose_reading(reading))

        assert result == "test-message-id"
        topic, data = mock_publisher.publish.call_args[0]
        assert topic.endswith("/topics/glucose-readings")
        assert json.loads(data) == reading


@respx.mock
@pytest.mark.asyncio
@patch("main.save_glucose_cache")
async def test_polling_loop_publishes_reading(mock_save_cache):
    """La boucle de polling publie chaque mesure, avec le patient et l'horodatage."""
    respx.get(f"{settings.PATIENT_URL}/status").mock(
        return_value=Response(200, json={"glucose_level": 150.0})
    )

    with patch("main.publisher", fake_publisher()) as mock_publisher:
        task = asyncio.create_task(main.polling_loop())
        await asyncio.sleep(0.1)  # Laisser le temps d'une lecture
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    message = json.loads(mock_publisher.publish.call_args[0][1])
    assert message["patient_id"] == "demo-patient"
    assert message["glucose_level"] == 150.0
    assert "timestamp" in message


@respx.mock
@patch("main.save_glucose_cache")
def test_poll_reads_caches_and_publishes(mock_save_cache):
    """POST /poll, l'appel de Cloud Scheduler : une lecture, mise en cache et publiée."""
    respx.get(f"{settings.PATIENT_URL}/status").mock(
        return_value=Response(200, json={"glucose_level": 150.0})
    )

    with patch("main.publisher", fake_publisher()) as mock_publisher:
        response = TestClient(app).post("/poll")

    assert response.status_code == 200
    body = response.json()
    assert body["patient_id"] == "demo-patient"
    assert body["glucose_level"] == 150.0
    assert body["message_id"] == "test-message-id"
    assert mock_save_cache.call_count == 1
    assert json.loads(mock_publisher.publish.call_args[0][1])["glucose_level"] == 150.0


@respx.mock
def test_poll_patient_unavailable_publishes_nothing():
    """Patient en erreur : 503, rien n'est publié, le planificateur rappellera."""
    respx.get(f"{settings.PATIENT_URL}/status").mock(return_value=Response(500))

    with patch("main.publisher", fake_publisher()) as mock_publisher:
        response = TestClient(app).post("/poll")

    assert response.status_code == 503
    assert not mock_publisher.publish.called


def test_polling_disabled_starts_no_loop(monkeypatch):
    """CGM_POLLING_ENABLED=false, comme sur Cloud Run : aucune boucle au démarrage."""
    monkeypatch.setattr(main.settings, "POLLING_ENABLED", False)

    with patch("main.polling_loop") as mock_loop:
        with TestClient(app):  # Le bloc with exécute le lifespan, démarrage puis arrêt
            pass

    assert not mock_loop.called