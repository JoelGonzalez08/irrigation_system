"""Pantalla de login mejorada para demo HMI (PySide6).

Credenciales demo: usuario `admin` / password `riego2026`.
Mejoras UX/UI:
- Tarjeta central flotante con sombra, gradiente de fondo y emblema.
- Estilos de foco, hover/pressed, boton mostrar/ocultar password.
- Flujo completo de teclado (Tab order + Enter en ambos campos).
- "Recordar usuario" persistido con QSettings.
- Estado de carga simulado (barra indeterminada) durante validacion.
- Animacion de sacudida (shake) ante error.
- Lockout anti-fuerza bruta: 3 fallos -> bloqueo 30 s con cuenta regresiva.
- Sanitizacion de entradas y servicio AuthService desacoplado.

Compatibilidad: mantiene `DEMO_USER`, `DEMO_PASS`, `validar_credenciales()`
y los atributos `txt_user`, `txt_pass`, `lbl_error`, `btn_ingresar`,
`btn_cancelar` y el metodo `_on_ingresar()`.
"""
from PySide6 import QtCore, QtGui, QtWidgets

DEMO_USER = "admin"
DEMO_PASS = "riego2026"

MAX_INTENTOS = 3
BLOQUEO_SEGUNDOS = 30
LATENCIA_SIMULADA_MS = 400
ORG_NAME = "RiegoPredictivo"
APP_NAME = "HMI-Login"


def sanitizar_usuario(usuario: str) -> str:
    """Limpia espacios y controles basicos del nombre de usuario."""
    if usuario is None:
        return ""
    # strip + colapsa espacios internos multiples, elimina saltos de linea
    limpio = " ".join(str(usuario).strip().split())
    return limpio


class AuthService:
    """Servicio de autenticacion desacoplado (demo hardcodeada).

    Punto unico para futura migracion a BD (bcrypt) u OAuth2/JWT sin
    tocar la UI. Sanitiza entradas y valida campos vacios.
    """

    def __init__(self, user: str = DEMO_USER, password: str = DEMO_PASS):
        self._user = user
        self._password = password

    def validar(self, usuario: str, password: str) -> tuple[bool, str]:
        """Retorna (ok, mensaje_error). mensaje vacio si ok."""
        u = sanitizar_usuario(usuario or "")
        p = (password or "")
        if not u or not p:
            return False, "Ingrese usuario y contraseña"
        if u == self._user and p == self._password:
            return True, ""
        return False, "Usuario o contraseña incorrectos"


_auth_default = AuthService()


def validar_credenciales(usuario: str, password: str) -> bool:
    """Compara contra credenciales hardcodeadas (demo, sin API)."""
    ok, _ = _auth_default.validar(usuario or "", password or "")
    return ok


class LoginDialog(QtWidgets.QDialog):
    """Dialogo modal de acceso previo al panel HMI (version mejorada)."""

    def __init__(self, parent=None, auth: AuthService | None = None):
        super().__init__(parent)
        self._auth = auth or _auth_default
        self._intentos_fallidos = 0
        self._bloqueado_restante = 0
        self._validando = False

        self.setWindowTitle("Acceso - Riego Predictivo")
        self.setModal(True)
        self.resize(430, 600)
        self.setMinimumSize(380, 540)

        self._settings = QtCore.QSettings(ORG_NAME, APP_NAME)

        self._construir_ui()
        self._cargar_usuario_recordado()
        self._configurar_timers()

    # ------------------------------------------------------------------
    # Construccion UI
    # ------------------------------------------------------------------
    def _construir_ui(self):
        self.setStyleSheet("""
            QDialog {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #11111b, stop:0.55 #181825, stop:1 #1e1e2e);
            }
            QLabel { color: #cdd6f4; font-family: 'Segoe UI', Arial; }
            QLabel#error { color: #f38ba8; font-size: 12px; }
            QLabel#hint { color: #6c7086; font-size: 11px; }
            QLabel#lockInfo { color: #f9e2af; font-size: 12px; font-weight: bold; }
            QLineEdit {
                background-color: #313244;
                color: #cdd6f4;
                border: 1px solid #45475a;
                border-radius: 8px;
                padding: 10px 12px;
                font-size: 13px;
                selection-background-color: #89b4fa;
            }
            QLineEdit:focus { border: 1px solid #89b4fa; background-color: #36374f; }
            QLineEdit:disabled { color: #6c7086; background-color: #262637; }
            QCheckBox { color: #a6adc8; font-size: 12px; spacing: 8px; }
            QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; border: 1px solid #45475a; background: #313244; }
            QCheckBox::indicator:checked { background: #89b4fa; border: 1px solid #89b4fa; }
            QPushButton {
                background-color: #89b4fa;
                color: #11111b;
                font-weight: bold;
                font-size: 13px;
                border-radius: 8px;
                padding: 10px 16px;
                border: none;
            }
            QPushButton:hover:!disabled { background-color: #b4befe; }
            QPushButton:pressed:!disabled { background-color: #74c7ec; }
            QPushButton:disabled { background-color: #45475a; color: #6c7086; }
            QPushButton#btnCancelar { background-color: #313244; color: #cdd6f4; font-weight: normal; }
            QPushButton#btnCancelar:hover:!disabled { background-color: #45475a; }
            QToolButton {
                background: transparent; border: none; color: #a6adc8; font-size: 14px; padding: 4px;
            }
            QToolButton:hover { color: #cdd6f4; }
            QProgressBar {
                background-color: #313244; border: none; border-radius: 4px;
                height: 6px; text-align: center;
            }
            QProgressBar::chunk { background-color: #89b4fa; border-radius: 4px; }
        """)

        raiz = QtWidgets.QVBoxLayout(self)
        raiz.setContentsMargins(28, 24, 28, 24)
        raiz.setSpacing(0)
        raiz.addStretch(1)

        # Tarjeta central flotante
        self.card = QtWidgets.QFrame()
        self.card.setMaximumWidth(370)
        self.card.setStyleSheet("""
            QFrame#loginCard {
                background-color: #1e1e2e;
                border: 1px solid #313244;
                border-radius: 16px;
            }
        """)
        self.card.setObjectName("loginCard")
        sombra = QtWidgets.QGraphicsDropShadowEffect(self.card)
        sombra.setBlurRadius(32)
        sombra.setOffset(0, 8)
        sombra.setColor(QtGui.QColor(0, 0, 0, 160))
        self.card.setGraphicsEffect(sombra)

        card_layout = QtWidgets.QVBoxLayout(self.card)
        card_layout.setContentsMargins(28, 26, 28, 24)
        card_layout.setSpacing(8)

        # Emblema + titulos
        logo = QtWidgets.QLabel("💧")
        logo.setAlignment(QtCore.Qt.AlignCenter)
        logo.setStyleSheet("font-size: 40px;")
        card_layout.addWidget(logo)

        titulo = QtWidgets.QLabel("Sistema IoT de Riego Predictivo")
        titulo.setAlignment(QtCore.Qt.AlignCenter)
        titulo.setStyleSheet("font-weight: bold; font-size: 15px; color: #89b4fa;")
        titulo.setWordWrap(True)
        card_layout.addWidget(titulo)

        subtitulo = QtWidgets.QLabel("Acceso de operador · Panel HMI")
        subtitulo.setAlignment(QtCore.Qt.AlignCenter)
        subtitulo.setStyleSheet("font-size: 12px; color: #a6adc8;")
        card_layout.addWidget(subtitulo)

        card_layout.addSpacing(8)

        # Campo usuario
        card_layout.addWidget(self._etiqueta("Usuario"))
        self.txt_user = QtWidgets.QLineEdit()
        self.txt_user.setPlaceholderText("Ej. admin")
        self.txt_user.setClearButtonEnabled(True)
        self.txt_user.setMaxLength(64)
        card_layout.addWidget(self.txt_user)

        card_layout.addSpacing(2)

        # Campo password + toggle visibilidad
        card_layout.addWidget(self._etiqueta("Contraseña"))
        pass_row = QtWidgets.QHBoxLayout()
        pass_row.setSpacing(0)
        pass_row.setContentsMargins(0, 0, 0, 0)
        self.txt_pass = QtWidgets.QLineEdit()
        self.txt_pass.setEchoMode(QtWidgets.QLineEdit.Password)
        self.txt_pass.setPlaceholderText("••••••")
        self.txt_pass.setMaxLength(128)
        pass_row.addWidget(self.txt_pass, 1)
        self.btn_toggle_pass = QtWidgets.QToolButton()
        self.btn_toggle_pass.setText("👁")
        self.btn_toggle_pass.setToolTip("Mostrar / ocultar contraseña")
        self.btn_toggle_pass.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.btn_toggle_pass.clicked.connect(self._on_toggle_password)
        # superponer el boton a la derecha dentro del campo
        self.txt_pass.setStyleSheet(self.txt_pass.styleSheet())
        pass_container = QtWidgets.QWidget()
        pass_layout = QtWidgets.QHBoxLayout(pass_container)
        pass_layout.setContentsMargins(0, 0, 0, 0)
        pass_layout.setSpacing(0)
        pass_layout.addWidget(self.txt_pass)
        # colocar el eye-button como hijo flotante a la derecha
        self.btn_toggle_pass.setParent(self.txt_pass)
        self.btn_toggle_pass.move(self.txt_pass.width() - 34, 6)
        self.btn_toggle_pass.resize(28, 24)
        card_layout.addWidget(pass_container)

        # Recordar + hint
        opts = QtWidgets.QHBoxLayout()
        self.chk_recordar = QtWidgets.QCheckBox("Recordar usuario")
        self.chk_recordar.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        opts.addWidget(self.chk_recordar)
        opts.addStretch(1)
        card_layout.addLayout(opts)

        # Error + bloqueo + progreso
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
        self.progress.setRange(0, 0)  # indeterminada
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.setVisible(False)
        card_layout.addWidget(self.progress)

        card_layout.addSpacing(6)

        # Botones
        self.btn_ingresar = QtWidgets.QPushButton("Ingresar")
        self.btn_ingresar.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.btn_ingresar.setDefault(True)
        card_layout.addWidget(self.btn_ingresar)

        self.btn_cancelar = QtWidgets.QPushButton("Cancelar")
        self.btn_cancelar.setObjectName("btnCancelar")
        self.btn_cancelar.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        card_layout.addWidget(self.btn_cancelar)



        # Centrar tarjeta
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

        # Orden de tabulacion: usuario -> pass -> recordar -> ingresar -> cancelar
        self.setTabOrder(self.txt_user, self.txt_pass)
        self.setTabOrder(self.txt_pass, self.chk_recordar)
        self.setTabOrder(self.chk_recordar, self.btn_ingresar)
        self.setTabOrder(self.btn_ingresar, self.btn_cancelar)

        self.txt_user.setFocus()

    def _etiqueta(self, texto: str) -> QtWidgets.QLabel:
        lbl = QtWidgets.QLabel(texto)
        lbl.setStyleSheet("font-size: 12px; font-weight: bold; color: #a6adc8;")
        return lbl

    def _configurar_timers(self):
        self._lock_timer = QtCore.QTimer(self)
        self._lock_timer.setInterval(1000)
        self._lock_timer.timeout.connect(self._tick_bloqueo)

    # ------------------------------------------------------------------
    # Recordar usuario (QSettings)
    # ------------------------------------------------------------------
    def _cargar_usuario_recordado(self):
        recordado = self._settings.value("usuario_recordado", "", type=str) or ""
        if recordado:
            self.txt_user.setText(recordado)
            self.chk_recordar.setChecked(True)
            self.txt_pass.setFocus()
        else:
            self.txt_user.setFocus()

    def _guardar_preferencia_usuario(self, ok: bool):
        if not ok:
            return
        if self.chk_recordar.isChecked():
            self._settings.setValue("usuario_recordado", sanitizar_usuario(self.txt_user.text()))
        else:
            self._settings.remove("usuario_recordado")

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------
    def _on_toggle_password(self):
        if self.txt_pass.echoMode() == QtWidgets.QLineEdit.Password:
            self.txt_pass.setEchoMode(QtWidgets.QLineEdit.Normal)
            self.btn_toggle_pass.setText("🙈")
        else:
            self.txt_pass.setEchoMode(QtWidgets.QLineEdit.Password)
            self.btn_toggle_pass.setText("👁")

    def _limpiar_error_al_escribir(self):
        if not self._bloqueado():
            self.lbl_error.setText("")

    def _bloqueado(self) -> bool:
        return self._bloqueado_restante > 0

    def _on_ingresar(self):
        """Valida con latencia simulada + lockout. Compatible con Enter y click."""
        if self._validando or self._bloqueado():
            return
        usuario = sanitizar_usuario(self.txt_user.text())
        # Refleja sanitizacion sin mover el cursor agresivamente
        if self.txt_user.text() != usuario:
            pos = self.txt_user.cursorPosition()
            self.txt_user.setText(usuario)
            self.txt_user.setCursorPosition(min(pos, len(usuario)))
        password = self.txt_pass.text()

        if not usuario or not password:
            self.lbl_error.setText("Ingrese usuario y contraseña")
            self._sacudir_tarjeta()
            (self.txt_user if not usuario else self.txt_pass).setFocus()
            return

        # Estado de carga
        self._validando = True
        self._set_controles_habilitados(False)
        self.lbl_error.setText("")
        self.progress.setVisible(True)
        QtCore.QTimer.singleShot(LATENCIA_SIMULADA_MS, self._completar_validacion)

    def _completar_validacion(self):
        ok, mensaje = self._auth.validar(self.txt_user.text(), self.txt_pass.text())
        self.progress.setVisible(False)
        self._validando = False

        if ok:
            self._intentos_fallidos = 0
            self._guardar_preferencia_usuario(True)
            self._set_controles_habilitados(True)
            self.accept()
            return

        self._intentos_fallidos += 1
        self.lbl_error.setText(mensaje)
        self.txt_pass.clear()
        self._sacudir_tarjeta()
        self.txt_pass.setFocus()

        restantes = MAX_INTENTOS - self._intentos_fallidos
        if restantes <= 0:
            self._iniciar_bloqueo()
        else:
            if restantes == 1:
                self.lbl_error.setText(mensaje + " · Último intento antes del bloqueo")
            self._set_controles_habilitados(True)

    # ------------------------------------------------------------------
    # Lockout
    # ------------------------------------------------------------------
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
            f"🔒 Demasiados intentos. Reintente en {self._bloqueado_restante} s"
        )

    def _set_controles_habilitados(self, enabled: bool):
        # Durante bloqueo todo queda deshabilitado salvo Cancelar
        bloqueado = self._bloqueado()
        self.txt_user.setEnabled(enabled and not bloqueado)
        self.txt_pass.setEnabled(enabled and not bloqueado)
        self.btn_ingresar.setEnabled(enabled and not bloqueado)
        self.chk_recordar.setEnabled(enabled and not bloqueado)
        self.btn_toggle_pass.setEnabled(enabled and not bloqueado)

    # ------------------------------------------------------------------
    # Animacion de error (shake)
    # ------------------------------------------------------------------
    def _sacudir_tarjeta(self):
        try:
            orig = self.card.pos()
            anim = QtCore.QPropertyAnimation(self.card, b"pos", self)
            anim.setDuration(320)
            anim.setLoopCount(1)
            amplitud = 10
            anim.setKeyValueAt(0.0, orig)
            anim.setKeyValueAt(0.2, orig + QtCore.QPoint(-amplitud, 0))
            anim.setKeyValueAt(0.4, orig + QtCore.QPoint(amplitud, 0))
            anim.setKeyValueAt(0.6, orig + QtCore.QPoint(-amplitud // 2, 0))
            anim.setKeyValueAt(0.8, orig + QtCore.QPoint(amplitud // 2, 0))
            anim.setKeyValueAt(1.0, orig)
            anim.start(QtCore.QAbstractAnimation.DeleteWhenStopped)
            self._shake_anim = anim  # retener referencia
        except Exception:
            pass

    def resizeEvent(self, event):  # reposiciona el ojo al redimensionar
        super().resizeEvent(event)
        try:
            if hasattr(self, "txt_pass") and hasattr(self, "btn_toggle_pass"):
                self.btn_toggle_pass.move(max(0, self.txt_pass.width() - 34), 6)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Helpers para tests (validacion sincrona sin latencia)
    # ------------------------------------------------------------------
    def intentar_login_sincrono(self, usuario: str, password: str) -> bool:
        """Atajo sincrono usado en tests (sin timers ni UI)."""
        ok, _ = self._auth.validar(usuario, password)
        return ok
