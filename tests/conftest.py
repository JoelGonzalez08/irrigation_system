"""Configuración global de fixtures para pytest."""
import os
import tempfile
import pytest

_WORKSPACE_TMP = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data", ".pytest_tmp"))
os.makedirs(_WORKSPACE_TMP, exist_ok=True)
tempfile.tempdir = _WORKSPACE_TMP


def pytest_sessionfinish(session, exitstatus):
    """Garantiza cierre ordenado de Qt/PySide6 antes de Py_FinalizeEx en Windows."""
    try:
        from PySide6 import QtCore, QtWidgets
        app = QtWidgets.QApplication.instance()
        if app is not None:
            for widget in list(app.topLevelWidgets()):
                widget.close()
                widget.deleteLater()
            app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
            app.processEvents()
            QtCore.QThreadPool.globalInstance().waitForDone(2000)
            app.quit()
            app.processEvents()
    except Exception:
        pass


@pytest.fixture
def sample_telemetry_dict():
    """Retorna un diccionario de telemetría de prueba."""
    return {
        "nodo_id": "ESP32-DEV-TEST",
        "timestamp": "2026-10-05T22:30:00Z",
        "temperatura": 27.5,
        "humedad_ambiente": 62.0,
        "humedad_suelo": 38.5,
        "luminosidad": 750.0
    }
