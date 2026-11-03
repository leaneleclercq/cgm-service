"""Configuration pytest commune aux tests locaux."""

from unittest.mock import MagicMock, patch

# main.py cree le client Firestore des son import.
# Ce patch le remplace par un faux client avant que les tests importent main :
# les tests unitaires et d'integration tournent sans credentials Google.
patch("google.cloud.firestore.Client", MagicMock()).start()