"""Tests End-to-End pour le CGM Service déployé.

Ces tests s'executent contre un service reel déployé sur Google Cloud Run.
Ils necessitent la variable d'environnement CGM_SERVICE_URL.

Usage:
    CGM_SERVICE_URL=$(gcloud run services describe cgm-service --region=europe-west1 --format='value(status.url)') uv run pytest tests/test_e2e.py -v
"""

import os

import httpx
import pytest

# URL du service déployé (requise)
SERVICE_URL = os.getenv("CGM_SERVICE_URL")


@pytest.fixture
def service_url():
    """Retourne l'URL du service déployé."""
    if not SERVICE_URL:
        pytest.skip("CGM_SERVICE_URL non définie - tests E2E ignores")
    return SERVICE_URL


class TestGlucoseEndpointE2E:
    """Tests E2E pour l'endpoint /glucose."""

    def test_get_glucose_returns_valid_response(self, service_url):
        """Test: L'endpoint /glucose retourne une réponse valide."""
        response = httpx.get(f"{service_url}/glucose", timeout=10.0)

        # Le service peut retourner 200 (succes) ou 502/503 (Patient Simulator indisponible)
        assert response.status_code in [200, 502, 503]

        if response.status_code == 200:
            data = response.json()
            assert "value" in data
            assert "timestamp" in data
            assert "sensor_id" in data
            assert 20.0 <= data["value"] <= 600.0

    def test_get_glucose_response_time(self, service_url):
        """Test: L'endpoint /glucose repond en moins de 10 secondes."""
        import time

        start = time.time()
        response = httpx.get(f"{service_url}/glucose", timeout=15.0)
        elapsed = time.time() - start

        assert response.status_code in [200, 502, 503]
        assert elapsed < 10.0, f"Temps de réponse trop long: {elapsed:.2f}s"


class TestHealthEndpointE2E:
    """Tests E2E pour l'endpoint /health."""

    def test_health_check_returns_valid_response(self, service_url):
        """Test: L'endpoint /health retourne une réponse valide."""
        response = httpx.get(f"{service_url}/health", timeout=10.0)

        assert response.status_code == 200
        data = response.json()

        assert data["status"] in ["healthy", "degraded"]
        assert data["service"] == "CGM Service"
        assert "version" in data
        assert "patient_simulator_url" in data
        assert "patient_simulator_reachable" in data

    def test_health_check_status_consistency(self, service_url):
        """Test: Le status est coherent avec patient_simulator_reachable."""
        response = httpx.get(f"{service_url}/health", timeout=10.0)

        assert response.status_code == 200
        data = response.json()

        if data["patient_simulator_reachable"]:
            assert data["status"] == "healthy"
        else:
            assert data["status"] == "degraded"


class TestOpenAPIE2E:
    """Tests E2E pour la documentation OpenAPI."""

    def test_openapi_docs_available(self, service_url):
        """Test: La documentation Swagger est accessible."""
        response = httpx.get(f"{service_url}/docs", timeout=10.0)
        assert response.status_code == 200

    def test_openapi_json_available(self, service_url):
        """Test: Le schema OpenAPI JSON est accessible."""
        response = httpx.get(f"{service_url}/openapi.json", timeout=10.0)
        assert response.status_code == 200
        data = response.json()
        assert "paths" in data
        assert "/glucose" in data["paths"]
        assert "/health" in data["paths"]