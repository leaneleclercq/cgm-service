"""Tests d'integration pour les endpoints API."""

import pytest
import respx
from httpx import Response
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock
from datetime import datetime, timezone
import httpx

import main
from main import app, settings


@pytest.fixture
def client():
    """Client de test FastAPI."""
    return TestClient(app)


@pytest.fixture(autouse=True)
def reset_cache():
    """Reset le cache Firestore avant chaque test."""
    # Mock Firestore pour chaque test
    with patch('main.db') as mock_db:
        mock_collection = MagicMock()
        mock_doc = MagicMock()
        mock_doc.exists = False
        mock_doc.to_dict.return_value = {}
        mock_collection.document.return_value = mock_doc
        mock_db.collection.return_value = mock_collection
        yield


class TestGlucoseEndpoint:
    """Tests d'integration pour l'endpoint /glucose."""

    @patch('main.get_glucose_cache')
    @respx.mock
    def test_get_glucose_no_cache_fallback(self, mock_get_cache, client):
        """Test: Le CGM fait un fallback si cache Firestore vide."""
        mock_get_cache.return_value = None
        
        # Mock l'appel direct au Patient Simulator
        respx.get(f"{settings.PATIENT_URL}/status").mock(
            return_value=Response(200, json={"glucose_level": 120.0})
        )
        
        response = client.get("/glucose")

        assert response.status_code == 200
        assert response.json()["value"] == 120.0

    @patch('main.get_glucose_cache')
    def test_get_glucose_from_cache(self, mock_get_cache, client):
        """Test: Le CGM retourne la valeur depuis Firestore."""
        mock_reading = main.GlucoseReading(
            value=120.0,
            timestamp=datetime.now(timezone.utc),
            sensor_id="CGM-001"
        )
        mock_get_cache.return_value = mock_reading

        response = client.get("/glucose")

        assert response.status_code == 200
        data = response.json()
        assert data["value"] == 120.0
        assert data["sensor_id"] == "CGM-001"
        assert "timestamp" in data

    @patch('main.get_glucose_cache')
    def test_get_glucose_cache_boundary_low(self, mock_get_cache, client):
        """Test: Le CGM retourne la valeur limite basse depuis Firestore (20 mg/dL)."""
        mock_reading = main.GlucoseReading(
            value=20.0,
            timestamp=datetime.now(timezone.utc)
        )
        mock_get_cache.return_value = mock_reading

        response = client.get("/glucose")

        assert response.status_code == 200
        assert response.json()["value"] == 20.0

    @patch('main.get_glucose_cache')
    def test_get_glucose_cache_boundary_high(self, mock_get_cache, client):
        """Test: Le CGM retourne la valeur limite haute depuis Firestore (600 mg/dL)."""
        mock_reading = main.GlucoseReading(
            value=600.0,
            timestamp=datetime.now(timezone.utc)
        )
        mock_get_cache.return_value = mock_reading

        response = client.get("/glucose")

        assert response.status_code == 200
        assert response.json()["value"] == 600.0


class TestHealthEndpoint:
    """Tests d'integration pour l'endpoint /health."""

    @respx.mock
    def test_health_check_healthy(self, client):
        """Test: Health check retourne healthy quand Patient Simulator est joignable."""
        respx.get(f"{settings.PATIENT_URL}/status").mock(
            return_value=Response(200, json={"glucose_level": 100.0})
        )

        response = client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "CGM Service"
        assert data["patient_simulator_reachable"] is True

    @respx.mock
    def test_health_check_degraded(self, client):
        """Test: Health check retourne degraded quand Patient Simulator est injoignable."""
        def raise_connect_error(_request):
            raise httpx.ConnectError("Connection refused")

        respx.get(f"{settings.PATIENT_URL}/status").mock(side_effect=raise_connect_error)

        response = client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "degraded"
        assert data["patient_simulator_reachable"] is False

    @respx.mock
    def test_health_check_degraded_on_http_error(self, client):
        """Test: Health check retourne degraded sur erreur HTTP."""
        respx.get(f"{settings.PATIENT_URL}/status").mock(
            return_value=Response(503, text="Service Unavailable")
        )

        response = client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "degraded"
        assert data["patient_simulator_reachable"] is False


class TestPollingLoop:
    """Tests d'integration pour le polling automatique."""

    @respx.mock
    @pytest.mark.asyncio
    @patch('main.save_glucose_cache')
    async def test_polling_loop_updates_cache(self, mock_save_cache):
        """Test: La boucle de polling met a jour Firestore."""
        import asyncio

        respx.get(f"{settings.PATIENT_URL}/status").mock(
            return_value=Response(200, json={"glucose_level": 150.0})
        )

        # Lancer le polling et l'arrêter apres une iteration
        task = asyncio.create_task(main.polling_loop())
        await asyncio.sleep(0.1)  # Laisser le temps de faire une lecture
        task.cancel()

        try:
            await task
        except asyncio.CancelledError:
            pass

        # Vérifier que save_glucose_cache a été appelé
        assert mock_save_cache.called
        call_args = mock_save_cache.call_args[0][0]
        assert call_args.value == 150.0

    @respx.mock
    @pytest.mark.asyncio
    async def test_polling_loop_handles_errors_gracefully(self):
        """Test: La boucle de polling continue malgre les erreurs."""
        import asyncio

        def raise_error(_request):
            raise httpx.ConnectError("Connection refused")

        respx.get(f"{settings.PATIENT_URL}/status").mock(side_effect=raise_error)

        # La boucle ne doit pas crasher
        task = asyncio.create_task(main.polling_loop())
        await asyncio.sleep(0.1)
        task.cancel()

        try:
            await task
        except asyncio.CancelledError:
            pass

        # Si on arrive ici sans exception, le test passe
        # Le polling a échoué mais la boucle continue

    @respx.mock
    @pytest.mark.asyncio
    @patch('main.save_glucose_cache')
    async def test_polling_loop_validates_glucose_range(self, mock_save_cache):
        """Test: Le polling rejette les valeurs hors plage."""
        import asyncio

        respx.get(f"{settings.PATIENT_URL}/status").mock(
            return_value=Response(200, json={"glucose_level": 10.0})  # Trop bas
        )

        task = asyncio.create_task(main.polling_loop())
        await asyncio.sleep(0.1)
        task.cancel()

        try:
            await task
        except asyncio.CancelledError:
            pass

        # Le cache ne doit pas être mis à jour avec une valeur invalide
        assert not mock_save_cache.called