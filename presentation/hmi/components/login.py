"""Pantalla de acceso y autenticación operativa para estación HMI SCADA (PySide6).

Credenciales demo de acceso: usuario `admin` / contraseña `riego2026`.
Diseño formal, sobrio e industrial sin emojis, con arquitectura de seguridad,
lockout de protección contra fuerza bruta y compatibilidad total de interfaces.
"""

from __future__ import annotations

import hmac
import os

from PySide6 import QtCore, QtGui, QtWidgets

try:
    from config import settings as _app_settings
    DEMO_USER = os.environ.get("HMI_OPERATOR_USER") or getattr(_app_settings, "HMI_OPERATOR_USER", "admin")
    DEMO_PASS = os.environ.get("HMI_OPERATOR_PASSWORD") or getattr(_app_settings, "HMI_OPERATOR_PASSWORD", "riego2026")
except Exception:
    DEMO_USER = os.environ.get("HMI_OPERATOR_USER", "admin")
    DEMO_PASS = os.environ.get("HMI_OPERATOR_PASSWORD", "riego2026")

MAX_INTENTOS = 3
BLOQUEO_SEGUNDOS = 30
LATENCIA_SIMULADA_MS = 350
ORG_NAME = "RiegoPredictivo"
APP_NAME = "HMI-Login"


def sanitizar_usuario(usuario: str) -> str:
    """Limpia espacios y caracteres de control del nombre de usuario."""
    if usuario is None:
        return ""
    limpio = " ".join(str(usuario).strip().split())
    return limpio


class AuthService:
    """Servicio de autenticación desacoplado para la estación de control."""

    def __init__(self, user: Optional[str] = None, password: Optional[str] = None):
        self._user = user if user is not None else (os.environ.get("HMI_OPERATOR_USER") or DEMO_USER)
        self._password = password if password is not None else (os.environ.get("HMI_OPERATOR_PASSWORD") or DEMO_PASS)

    def validar(self, usuario: str, password: str) -> tuple[bool, str]:
        """Retorna (ok, mensaje_error) utilizando comparación en tiempo constante (hmac.compare_digest)."""
        u = sanitizar_usuario(usuario or "")
        p = password or ""
        if not u or not p:
            return False, "Especifique usuario y contraseña de operador"
        user_ok = hmac.compare_digest(u.encode("utf-8"), str(self._user).encode("utf-8"))
        pass_ok = hmac.compare_digest(p.encode("utf-8"), str(self._password).encode("utf-8"))
        if user_ok and pass_ok:
            return True, ""
        return False, "Credenciales no autorizadas"


_auth_default = AuthService()


def validar_credenciales(usuario: str, password: str) -> bool:
    """Compara contra credenciales hardcodeadas (demo de estación)."""
    ok, _ = _auth_default.validar(usuario or "", password or "")
    return ok


class LoginDialog(QtWidgets.QDialog):
    """Diálogo modal de autenticación para acceso a la estación HMI."""

    def __init__(self, parent=None, auth: AuthService | None = None):
        super().__init__(parent)
        self._auth = auth or _auth_default
        self._intentos_fallidos = 0
        self._bloqueado_restante = 0
        self._validando = False

        self.setWindowTitle("Autenticación Operativa · Estación SCADA")
        self.setModal(True)
        self.resize(440, 580)
        self.setMinimumSize(400, 520)

        self._settings = QtCore.QSettings(ORG_NAME, APP_NAME)

        self._construir_ui()
        self._cargar_usuario_recordado()
        self._configurar_timers()

    def _construir_ui(self):
        self.setStyleSheet("""
            QDialog {
                background-color: #0c111a;
            }
            QLabel {
                color: #e2e8f0;
                font-family: 'Segoe UI', 'Inter', Arial, sans-serif;
            }
            QLabel#error {
                color: #ef4444;
                font-size: 11px;
                font-weight: 700;
                font-family: 'Cascadia Code', 'Consolas', monospace;
            }
            QLabel#hint {
                color: #627594;
                font-size: 10px;
            }
            QLabel#lockInfo {
                color: #f59e0b;
                font-size: 11px;
                font-weight: 700;
                font-family: 'Cascadia Code', 'Consolas', monospace;
            }
            QLineEdit {
                background-color: #131a26;
                color: #e2e8f0;
                border: 1px solid #25334a;
                border-radius: 4px;
                padding: 9px 12px;
                font-size: 12px;
                font-family: 'Cascadia Code', 'Consolas', monospace;
                selection-background-color: #38bdf8;
                selection-color: #0c111a;
            }
            QLineEdit:focus {
                border: 1px solid #38bdf8;
                background-color: #192233;
            }
            QLineEdit:disabled {
                color: #627594;
                background-color: #0f1622;
                border-color: #1b2433;
            }
            QCheckBox {
                color: #94a3b8;
                font-size: 11px;
                spacing: 8px;
            }
            QCheckBox::indicator {
                width: 14px;
                height: 14px;
                border-radius: 3px;
                border: 1px solid #364763;
                background: #131a26;
            }
            QCheckBox::indicator:checked {
                background: #38bdf8;
                border-color: #38bdf8;
            }
            QPushButton {
                background-color: #38bdf8;
                color: #0c111a;
                font-weight: 800;
                font-size: 12px;
                letter-spacing: 0.6px;
                border-radius: 4px;
                padding: 10px 16px;
                border: 1px solid #38bdf8;
            }
            QPushButton:hover:!disabled {
                background-color: #93c5fd;
                border-color: #93c5fd;
            }
            QPushButton:pressed:!disabled {
                background-color: #0284c7;
            }
            QPushButton:disabled {
                background-color: #1f2937;
                color: #627594;
                border-color: #25334a;
            }
            QPushButton#btnCancelar {
                background-color: #131a26;
                color: #94a3b8;
                font-weight: 700;
                border: 1px solid #25334a;
            }
            QPushButton#btnCancelar:hover:!disabled {
                background-color: #192233;
                color: #e2e8f0;
                border-color: #364763;
            }
            QToolButton#btnTogglePass {
                background-color: #192233;
                border: 1px solid #25334a;
                color: #94a3b8;
                font-size: 10px;
                font-weight: 800;
                font-family: 'Cascadia Code', 'Consolas', monospace;
                border-radius: 3px;
                padding: 2px 6px;
            }
            QToolButton#btnTogglePass:hover {
                color: #38bdf8;
                border-color: #38bdf8;
            }
            QProgressBar {
                background-color: #131a26;
                border: 1px solid #25334a;
                border-radius: 2px;
                height: 4px;
                text-align: center;
            }
            QProgressBar::chunk {
                background-color: #38bdf8;
            }
        """)

        raiz = QtWidgets.QVBoxLayout(self)
        raiz.setContentsMargins(24, 20, 24, 20)
        raiz.setSpacing(0)
        raiz.addStretch(1)

        # Tarjeta central industrial
        self.card = QtWidgets.QFrame()
        self.card.setMaximumWidth(390)
        self.card.setStyleSheet("""
            QFrame#loginCard {
                background-color: #131a26;
                border: 1px solid #25334a;
                border-radius: 6px;
            }
        """)
        self.card.setObjectName("loginCard")

        sombra = QtWidgets.QGraphicsDropShadowEffect(self.card)
        sombra.setBlurRadius(24)
        sombra.setOffset(0, 6)
        sombra.setColor(QtGui.QColor(0, 0, 0, 180))
        self.card.setGraphicsEffect(sombra)

        card_layout = QtWidgets.QVBoxLayout(self.card)
        card_layout.setContentsMargins(26, 24, 26, 22)
        card_layout.setSpacing(8)

        # Cabecera técnica de estación
        lbl_badge_top = QtWidgets.QLabel("[ SCADA CORE · UTB ]")
        lbl_badge_top.setAlignment(QtCore.Qt.AlignCenter)
        lbl_badge_top.setStyleSheet(
            "font-size: 10px; font-weight: 800; color: #38bdf8; letter-spacing: 1.5px; font-family: 'Cascadia Code', monospace;"
        )
        card_layout.addWidget(lbl_badge_top)

        titulo = QtWidgets.QLabel("SISTEMA CIBERFÍSICO DE RIEGO")
        titulo.setAlignment(QtCore.Qt.AlignCenter)
        titulo.setStyleSheet("font-weight: 800; font-size: 14px; color: #e2e8f0; letter-spacing: 0.8px;")
        titulo.setWordWrap(True)
        card_layout.addWidget(titulo)

        subtitulo = QtWidgets.QLabel("Control Predictivo y Supervisión Operativa en Tiempo Real")
        subtitulo.setAlignment(QtCore.Qt.AlignCenter)
        subtitulo.setStyleSheet("font-size: 11px; color: #94a3b8;")
        card_layout.addWidget(subtitulo)

        sep = QtWidgets.QFrame()
        sep.setFrameShape(QtWidgets.QFrame.HLine)
        sep.setStyleSheet("background-color: #25334a; height: 1px; margin: 4px 0;")
        card_layout.addWidget(sep)

        # Campo usuario
        lbl_u = self._etiqueta("OPERADOR / USUARIO")
        card_layout.addWidget(lbl_u)
        self.txt_user = QtWidgets.QLineEdit()
        self.txt_user.setPlaceholderText("Identificador de acceso (ej. admin)")
        self.txt_user.setClearButtonEnabled(True)
        self.txt_user.setMaxLength(64)
        card_layout.addWidget(self.txt_user)

        card_layout.addSpacing(2)

        # Campo contraseña + toggle
        lbl_p = self._etiqueta("CLAVE DE AUTORIZACIÓN")
        card_layout.addWidget(lbl_p)

        pass_row = QtWidgets.QHBoxLayout()
        pass_row.setSpacing(6)
        self.txt_pass = QtWidgets.QLineEdit()
        self.txt_pass.setEchoMode(QtWidgets.QLineEdit.Password)
        self.txt_pass.setPlaceholderText("••••••••")
        self.txt_pass.setMaxLength(128)
        pass_row.addWidget(self.txt_pass, 1)

        self.btn_toggle_pass = QtWidgets.QToolButton()
        self.btn_toggle_pass.setObjectName("btnTogglePass")
        self.btn_toggle_pass.setText("VER")
        self.btn_toggle_pass.setToolTip("Alternar visibilidad de contraseña")
        self.btn_toggle_pass.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.btn_toggle_pass.setFixedSize(54, 32)
        self.btn_toggle_pass.clicked.connect(self._on_toggle_password)
        pass_row.addWidget(self.btn_toggle_pass)
        card_layout.addLayout(pass_row)

        # Recordar usuario
        opts = QtWidgets.QHBoxLayout()
        self.chk_recordar = QtWidgets.QCheckBox("Persistir usuario en estación")
        self.chk_recordar.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        opts.addWidget(self.chk_recordar)
        opts.addStretch(1)
        card_layout.addLayout(opts)

        # Mensajes de error y estado
        self.lbl_error = QtWidgets.QLabel("")
        self.lbl_error.setObjectName("error")
        self.lbl_error.setWordWrap(True)
        card_layout.addWidget(self.lbl_error)

        self.lbl_bloqueo = QtWidgets.QLabel("")
        self.lbl_bloqueo.setObjectName("lockInfo")
        self.lbl_bloqueo.setWordWrap(True)
        self.lbl_bloqueo.setVisible(False)
        card_layout.addWidget(self.lbl_bloqueo)

        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setVisible(False)
        card_layout.addWidget(self.progress)

        card_layout.addSpacing(6)

        # Botones de acción
        self.btn_ingresar = QtWidgets.QPushButton("INICIAR SESIÓN")
        self.btn_ingresar.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.btn_ingresar.setDefault(True)
        self.btn_ingresar.setAutoDefault(True)
        card_layout.addWidget(self.btn_ingresar)

        self.btn_cancelar = QtWidgets.QPushButton("CANCELAR")
        self.btn_cancelar.setObjectName("btnCancelar")
        self.btn_cancelar.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.btn_cancelar.setAutoDefault(False)
        card_layout.addWidget(self.btn_cancelar)

        # Pie con nota técnica
        lbl_pie = QtWidgets.QLabel("Estación autorizada · ISO/IEC 25010 & Clean Architecture")
        lbl_pie.setAlignment(QtCore.Qt.AlignCenter)
        lbl_pie.setObjectName("hint")
        card_layout.addWidget(lbl_pie)

        fila_centro = QtWidgets.QHBoxLayout()
        fila_centro.addStretch(1)
        fila_centro.addWidget(self.card)
        fila_centro.addStretch(1)
        raiz.addLayout(fila_centro)
        raiz.addStretch(1)

        # Conexiones
        self.btn_ingresar.clicked.connect(self._on_ingresar)
        self.btn_cancelar.clicked.connect(self.reject)
        self.txt_user.returnPressed.connect(self._on_ingresar)
        self.txt_pass.returnPressed.connect(self._on_ingresar)
        self.txt_user.textChanged.connect(self._limpiar_error_al_escribir)
        self.txt_pass.textChanged.connect(self._limpiar_error_al_escribir)

    def _etiqueta(self, texto: str) -> QtWidgets.QLabel:
        lbl = QtWidgets.QLabel(texto)
        lbl.setStyleSheet(
            "font-size: 10px; font-weight: 800; color: #94a3b8; letter-spacing: 0.8px; font-family: 'Segoe UI', Arial;"
        )
        return lbl

    def _configurar_timers(self):
        self._lock_timer = QtCore.QTimer(self)
        self._lock_timer.setInterval(1000)
        self._lock_timer.timeout.connect(self._tick_bloqueo)

    def _cargar_usuario_recordado(self):
        recordado = self._settings.value("usuario_recordado", "", type=str)
        if recordado:
            self.txt_user.setText(recordado)
            self.chk_recordar.setChecked(True)
            self.txt_pass.setFocus()
        else:
            self.txt_user.setFocus()

    def _guardar_preferencia_usuario(self, recordado: bool):
        if recordado and self.chk_recordar.isChecked():
            self._settings.setValue("usuario_recordado", self.txt_user.text().strip())
        else:
            self._settings.remove("usuario_recordado")

    def _on_toggle_password(self):
        if self.txt_pass.echoMode() == QtWidgets.QLineEdit.Password:
            self.txt_pass.setEchoMode(QtWidgets.QLineEdit.Normal)
            self.btn_toggle_pass.setText("OCULTAR")
        else:
            self.txt_pass.setEchoMode(QtWidgets.QLineEdit.Password)
            self.btn_toggle_pass.setText("VER")

    def _limpiar_error_al_escribir(self):
        if not self._bloqueado():
            self.lbl_error.setText("")

    def _bloqueado(self) -> bool:
        return self._bloqueado_restante > 0

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        if event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            self._on_ingresar()
            event.accept()
            return
        elif event.key() == QtCore.Qt.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_ingresar(self):
        if self._validando or self._bloqueado():
            return
        usuario = sanitizar_usuario(self.txt_user.text())
        if self.txt_user.text() != usuario:
            pos = self.txt_user.cursorPosition()
            self.txt_user.setText(usuario)
            self.txt_user.setCursorPosition(min(pos, len(usuario)))
        password = self.txt_pass.text()

        if not usuario or not password:
            self.lbl_error.setText("[ERROR] Especifique usuario y clave de operador")
            self._sacudir_tarjeta()
            (self.txt_user if not usuario else self.txt_pass).setFocus()
            return

        ok, mensaje = self._auth.validar(usuario, password)
        if ok:
            self._intentos_fallidos = 0
            self._guardar_preferencia_usuario(True)
            self.accept()
            return

        self._intentos_fallidos += 1
        self.lbl_error.setText(f"[RECHAZADO] {mensaje}")
        self.txt_pass.clear()
        self._sacudir_tarjeta()
        self.txt_pass.setFocus()

        restantes = MAX_INTENTOS - self._intentos_fallidos
        if restantes <= 0:
            self._iniciar_bloqueo()
        else:
            if restantes == 1:
                self.lbl_error.setText(f"[ALERTA] {mensaje} · Último intento antes de bloqueo")
            self._set_controles_habilitados(True)

    def _iniciar_bloqueo(self):
        self._bloqueado_restante = BLOQUEO_SEGUNDOS
        self._set_controles_habilitados(False)
        self.lbl_bloqueo.setVisible(True)
        self._actualizar_texto_bloqueo()
        self._lock_timer.start()

    def _tick_bloqueo(self):
        self._bloqueado_restante -= 1
        if self._bloqueado_restante <= 0:
            self._lock_timer.stop()
            self._bloqueado_restante = 0
            self._intentos_fallidos = 0
            self.lbl_bloqueo.setVisible(False)
            self.lbl_error.setText("")
            self._set_controles_habilitados(True)
            self.txt_pass.setFocus()
        else:
            self._actualizar_texto_bloqueo()

    def _actualizar_texto_bloqueo(self):
        self.lbl_bloqueo.setText(
            f"[BLOQUEO DE SEGURIDAD] Exceso de intentos fallidos. Reintente en {self._bloqueado_restante} s"
        )

    def _set_controles_habilitados(self, enabled: bool):
        bloqueado = self._bloqueado()
        self.txt_user.setEnabled(enabled and not bloqueado)
        self.txt_pass.setEnabled(enabled and not bloqueado)
        self.btn_ingresar.setEnabled(enabled and not bloqueado)
        self.btn_cancelar.setEnabled(enabled and not bloqueado)
        self.chk_recordar.setEnabled(enabled and not bloqueado)
        self.btn_toggle_pass.setEnabled(enabled and not bloqueado)

    def _sacudir_tarjeta(self):
        try:
            orig = self.card.pos()
            anim = QtCore.QPropertyAnimation(self.card, b"pos", self)
            anim.setDuration(300)
            anim.setLoopCount(1)
            amplitud = 8
            anim.setKeyValueAt(0.0, orig)
            anim.setKeyValueAt(0.2, orig + QtCore.QPoint(-amplitud, 0))
            anim.setKeyValueAt(0.4, orig + QtCore.QPoint(amplitud, 0))
            anim.setKeyValueAt(0.6, orig + QtCore.QPoint(-amplitud // 2, 0))
            anim.setKeyValueAt(0.8, orig + QtCore.QPoint(amplitud // 2, 0))
            anim.setKeyValueAt(1.0, orig)
            anim.start(QtCore.QAbstractAnimation.DeleteWhenStopped)
            self._shake_anim = anim
        except Exception:
            pass
