"""Configuration pytest commune aux tests locaux."""

import os
from unittest.mock import MagicMock, patch

# Configuration du projet pour les tests locaux
os.environ.setdefault("CGM_PROJECT_ID", "test-project")
os.environ.setdefault("CGM_GLUCOSE_READINGS_TOPIC", "glucose-readings")

# Simulation des clients Google Cloud
patch("google.cloud.firestore.Client", MagicMock()).start()
patch("google.cloud.pubsub_v1.PublisherClient", MagicMock()).start()