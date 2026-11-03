"""Tests unitaires pour les modeles Pydantic."""

import pytest

from main import GlucoseReading, PatientSimulatorError


class TestGlucoseReadingModel:
    """Tests unitaires pour le modele GlucoseReading."""

    def test_valid_glucose_reading(self):
        """Test: Creation d'une lecture valide."""
        reading = GlucoseReading(value=120.0)
        assert reading.value == 120.0
        assert reading.sensor_id == "CGM-001"
        assert reading.timestamp is not None

    def test_glucose_reading_minimum_valid(self):
        """Test: Valeur minimum valide (20 mg/dL)."""
        reading = GlucoseReading(value=20.0)
        assert reading.value == 20.0

    def test_glucose_reading_maximum_valid(self):
        """Test: Valeur maximum valide (600 mg/dL)."""
        reading = GlucoseReading(value=600.0)
        assert reading.value == 600.0

    def test_glucose_reading_below_minimum(self):
        """Test: Valeur en dessous du minimum leve une erreur."""
        with pytest.raises(ValueError):
            GlucoseReading(value=19.9)

    def test_glucose_reading_above_maximum(self):
        """Test: Valeur au dessus du maximum leve une erreur."""
        with pytest.raises(ValueError):
            GlucoseReading(value=600.1)

    def test_glucose_reading_custom_sensor_id(self):
        """Test: Creation d'une lecture avec sensor_id personnalise."""
        reading = GlucoseReading(value=100.0, sensor_id="CGM-CUSTOM")
        assert reading.sensor_id == "CGM-CUSTOM"


class TestPatientSimulatorError:
    """Tests unitaires pour l'exception PatientSimulatorError."""

    def test_error_with_message_only(self):
        """Test: Creation d'erreur avec message uniquement."""
        error = PatientSimulatorError("Test error")
        assert error.message == "Test error"
        assert error.status_code is None

    def test_error_with_status_code(self):
        """Test: Creation d'erreur avec code HTTP."""
        error = PatientSimulatorError("Server error", status_code=500)
        assert error.message == "Server error"
        assert error.status_code == 500

    def test_error_string_representation(self):
        """Test: Representation string de l'erreur."""
        error = PatientSimulatorError("Test error")
        assert str(error) == "Test error"