"""Paleta y hoja de estilos centralizada para la HMI en PySide6.

Diseño industrial, operativo y formal para estación SCADA de monitoreo agro-tecnológico.
Elimina cualquier elemento informal, infantil o caricaturesco, priorizando tipografía técnica,
contrastes de instrumentación de campo y jerarquía visual de nivel industrial.
"""

from __future__ import annotations


# Paleta Minimalista Industrial SCADA (Deep Slate + Clean Precision Accents)
COLORS = {
    # Fondos y superficies de instrumentación
    "base": "#0a0e17",         # Fondo maestro de la estación (Obsidian Charcoal)
    "mantle": "#101725",       # Paneles secundarios y barras de herramientas
    "crust": "#070a10",        # Consolas, terminales y visores de datos
    "surface": "#111827",      # Tarjetas de proceso y áreas de trabajo (Slate-900)
    "surface1": "#1e293b",     # Bordes sutiles de separación (Slate-800)
    "surface2": "#334155",     # Bordes de realce y estados de hover (Slate-700)
    "overlay": "#64748b",      # Subtextos técnicos de baja prioridad (Slate-500)

    # Tipografía técnica
    "text": "#f8fafc",         # Texto principal de alta legibilidad (Slate-50)
    "subtext": "#94a3b8",      # Etiquetas secundarias y unidades (Slate-400)

    # Acentos de telemetría y supervisión de procesos
    "blue": "#38bdf8",         # Telemetría de agua, humedad y comandos de control (Sky-400)
    "sapphire": "#0284c7",     # Pulsado y acentos de navegación (Sky-600)
    "green": "#10b981",        # Estados nominales, óptimos y confirmaciones (Emerald-500)
    "yellow": "#f59e0b",       # Advertencias, umbrales de alerta y estados HITL (Amber-500)
    "red": "#ef4444",          # Alarmas críticas, fallos y parada de emergencia (Crimson-500)
    "maroon": "#991b1b",       # Pulsado de parada de emergencia (Red-800)
    "teal": "#2dd4bf",         # Humedad ambiente y variables secundarias (Teal-400)
    "peach": "#fb923c",        # Temperatura de campo y estrés térmico (Orange-400)
    "mauve": "#a78bfa",        # Auditoría matemática y citas científicas (Purple-400)
    "lavender": "#bfdbfe",     # Hover de botones principales
}

FONT_FAMILY = "'Segoe UI', 'Inter', -apple-system, Arial, sans-serif"
MONO_FONT_FAMILY = "'Cascadia Code', 'Consolas', 'Courier New', monospace"


def construir_estilo() -> str:
    c = COLORS
    return f"""
        QMainWindow, QDialog {{
            background-color: {c['base']};
        }}
        QWidget {{
            color: {c['text']};
            font-family: {FONT_FAMILY};
            font-size: 12px;
        }}
        QMenuBar {{
            background-color: {c['mantle']};
            color: {c['subtext']};
            border-bottom: 1px solid {c['surface1']};
            padding: 3px 6px;
        }}
        QMenuBar::item {{
            background: transparent;
            padding: 4px 10px;
            border-radius: 4px;
        }}
        QMenuBar::item:selected {{
            background-color: {c['surface1']};
            color: {c['text']};
        }}
        QMenu {{
            background-color: {c['mantle']};
            color: {c['text']};
            border: 1px solid {c['surface2']};
            border-radius: 4px;
            padding: 4px;
        }}
        QMenu::item {{
            padding: 6px 24px 6px 12px;
            border-radius: 3px;
        }}
        QMenu::item:selected {{
            background-color: {c['surface1']};
            color: {c['blue']};
        }}
        QMenu::separator {{
            height: 1px;
            background: {c['surface1']};
            margin: 4px 6px;
        }}
        QStatusBar {{
            background-color: {c['mantle']};
            color: {c['subtext']};
            border-top: 1px solid {c['surface1']};
            padding: 2px 8px;
        }}
        QStatusBar QLabel {{
            color: {c['subtext']};
            padding: 0 8px;
            font-family: {MONO_FONT_FAMILY};
            font-size: 11px;
        }}
        QLabel {{
            background: transparent;
        }}
        QLabel#tituloApp {{
            font-size: 15px;
            font-weight: 800;
            color: {c['text']};
            letter-spacing: 0.6px;
        }}
        QLabel#subtituloApp {{
            font-size: 11px;
            color: {c['subtext']};
            letter-spacing: 0.2px;
        }}
        QLabel#cardTitle {{
            font-size: 10px;
            font-weight: 700;
            color: {c['subtext']};
            letter-spacing: 0.8px;
            text-transform: uppercase;
        }}
        QLabel#cardValue {{
            font-size: 20px;
            font-weight: 800;
            font-family: {MONO_FONT_FAMILY};
        }}
        QLabel#cardDetalle {{
            font-size: 10px;
            color: {c['overlay']};
        }}
        QLabel#cardStats {{
            font-size: 10px;
            color: {c['subtext']};
            font-family: {MONO_FONT_FAMILY};
        }}
        QLabel#estadoPill {{
            border-radius: 10px;
            padding: 2px 8px;
            font-size: 9px;
            font-weight: 700;
            letter-spacing: 0.5px;
            font-family: {MONO_FONT_FAMILY};
        }}
        QLabel#estadoPill[estado="ok"] {{
            background-color: rgba(16, 185, 129, 0.12);
            color: {c['green']};
            border: 1px solid rgba(16, 185, 129, 0.30);
        }}
        QLabel#estadoPill[estado="warn"] {{
            background-color: rgba(245, 158, 11, 0.12);
            color: {c['yellow']};
            border: 1px solid rgba(245, 158, 11, 0.30);
        }}
        QLabel#estadoPill[estado="critical"] {{
            background-color: rgba(239, 68, 68, 0.14);
            color: {c['red']};
            border: 1px solid rgba(239, 68, 68, 0.35);
        }}
        QLabel#estadoPill[estado="neutral"] {{
            background-color: rgba(100, 116, 139, 0.12);
            color: {c['subtext']};
            border: 1px solid rgba(100, 116, 139, 0.25);
        }}
        QLabel#estadoPill[estado="offline"] {{
            background-color: rgba(100, 116, 139, 0.10);
            color: {c['overlay']};
            border: 1px solid rgba(100, 116, 139, 0.20);
        }}
        QLabel#statusBadge {{
            border-radius: 12px;
            padding: 3px 10px;
            font-size: 10px;
            font-weight: 700;
            letter-spacing: 0.5px;
            font-family: {MONO_FONT_FAMILY};
            border: 1px solid transparent;
        }}
        QLabel#statusBadge[nivel="ok"] {{
            background-color: rgba(16, 185, 129, 0.12);
            color: {c['green']};
            border-color: rgba(16, 185, 129, 0.28);
        }}
        QLabel#statusBadge[nivel="info"] {{
            background-color: rgba(56, 189, 248, 0.12);
            color: {c['blue']};
            border-color: rgba(56, 189, 248, 0.28);
        }}
        QLabel#statusBadge[nivel="warn"] {{
            background-color: rgba(245, 158, 11, 0.12);
            color: {c['yellow']};
            border-color: rgba(245, 158, 11, 0.28);
        }}
        QLabel#statusBadge[nivel="critical"] {{
            background-color: rgba(239, 68, 68, 0.14);
            color: {c['red']};
            border-color: rgba(239, 68, 68, 0.32);
        }}
        QLabel#statusBadge[nivel="neutral"] {{
            background-color: {c['surface1']};
            color: {c['subtext']};
            border-color: {c['surface2']};
        }}
        QLabel#statusBadge[nivel="offline"] {{
            background-color: rgba(100, 116, 139, 0.10);
            color: {c['overlay']};
            border-color: {c['surface1']};
        }}
        QGroupBox {{
            color: {c['text']};
            font-weight: 700;
            font-size: 11px;
            letter-spacing: 0.5px;
            text-transform: uppercase;
            border: 1px solid {c['surface1']};
            border-radius: 6px;
            margin-top: 8px;
            padding-top: 12px;
            background-color: {c['surface']};
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 12px;
            padding: 0 6px;
            background-color: {c['surface']};
            color: {c['subtext']};
        }}
        QFrame#metricCard {{
            background-color: {c['surface']};
            border: 1px solid {c['surface1']};
            border-radius: 6px;
        }}
        QFrame#metricCard:hover {{
            border-color: {c['surface2']};
        }}
        QFrame#kpiTile {{
            background-color: {c['surface']};
            border: 1px solid {c['surface1']};
            border-radius: 6px;
        }}
        QFrame#kpiTile:hover {{
            border-color: {c['surface2']};
        }}
        QLabel#kpiTitle {{
            font-size: 10px;
            font-weight: 700;
            color: {c['overlay']};
            letter-spacing: 0.7px;
        }}
        QLabel#kpiValue {{
            font-size: 17px;
            font-weight: 800;
            color: {c['text']};
            font-family: {MONO_FONT_FAMILY};
        }}
        QLabel#kpiSub {{
            font-size: 10px;
            color: {c['overlay']};
        }}
        QFrame#banner {{
            border-radius: 4px;
            padding: 8px 12px;
        }}
        QFrame#banner[nivel="info"] {{
            background-color: rgba(56, 189, 248, 0.08);
            border-left: 4px solid {c['blue']};
            border-top: 1px solid rgba(56, 189, 248, 0.20);
            border-right: 1px solid rgba(56, 189, 248, 0.20);
            border-bottom: 1px solid rgba(56, 189, 248, 0.20);
        }}
        QFrame#banner[nivel="warn"] {{
            background-color: rgba(245, 158, 11, 0.08);
            border-left: 4px solid {c['yellow']};
            border-top: 1px solid rgba(245, 158, 11, 0.20);
            border-right: 1px solid rgba(245, 158, 11, 0.20);
            border-bottom: 1px solid rgba(245, 158, 11, 0.20);
        }}
        QFrame#banner[nivel="critical"] {{
            background-color: rgba(239, 68, 68, 0.10);
            border-left: 4px solid {c['red']};
            border-top: 1px solid rgba(239, 68, 68, 0.25);
            border-right: 1px solid rgba(239, 68, 68, 0.25);
            border-bottom: 1px solid rgba(239, 68, 68, 0.25);
        }}
        QLabel#bannerIcon {{
            font-size: 11px;
            font-weight: 800;
            font-family: {MONO_FONT_FAMILY};
            letter-spacing: 0.5px;
        }}
        QLabel#bannerTexto {{
            font-size: 11px;
            font-weight: 600;
        }}
        QLabel#toast {{
            border-radius: 4px;
            padding: 8px 14px;
            font-size: 11px;
            font-weight: 700;
            font-family: {MONO_FONT_FAMILY};
            border: 1px solid {c['surface2']};
        }}
        QLabel#toast[nivel="info"] {{
            background-color: {c['mantle']};
            color: {c['blue']};
            border-color: {c['blue']};
        }}
        QLabel#toast[nivel="ok"] {{
            background-color: {c['mantle']};
            color: {c['green']};
            border-color: {c['green']};
        }}
        QLabel#toast[nivel="warn"] {{
            background-color: {c['mantle']};
            color: {c['yellow']};
            border-color: {c['yellow']};
        }}
        QLabel#toast[nivel="critical"] {{
            background-color: {c['mantle']};
            color: {c['red']};
            border-color: {c['red']};
        }}
        QPushButton {{
            background-color: {c['surface1']};
            color: {c['text']};
            font-weight: 700;
            font-size: 11px;
            border-radius: 4px;
            padding: 8px 12px;
            border: 1px solid {c['surface2']};
            letter-spacing: 0.4px;
        }}
        QPushButton:hover:!disabled {{
            background-color: {c['surface2']};
            border-color: {c['blue']};
            color: #ffffff;
        }}
        QPushButton:pressed:!disabled {{
            background-color: {c['surface1']};
        }}
        QPushButton:disabled {{
            background-color: {c['mantle']};
            color: {c['overlay']};
            border-color: {c['surface1']};
        }}
        QPushButton#btnPrimario {{
            background-color: {c['blue']};
            color: {c['base']};
            font-weight: 800;
            border: 1px solid {c['blue']};
        }}
        QPushButton#btnPrimario:hover:!disabled {{
            background-color: {c['lavender']};
            color: {c['base']};
        }}
        QPushButton#btnEmergencia {{
            background-color: {c['red']};
            color: #ffffff;
            font-size: 11px;
            font-weight: 900;
            letter-spacing: 0.4px;
            border-radius: 4px;
            padding: 10px 6px;
            border: 1px solid {c['maroon']};
        }}
        QPushButton#btnEmergencia:hover:!disabled {{
            background-color: {c['maroon']};
        }}
        QPushButton#btnReset {{
            background-color: {c['mantle']};
            color: {c['red']};
            border: 1px solid {c['red']};
            font-weight: 800;
        }}
        QPushButton#btnReset:hover:!disabled {{
            background-color: rgba(239, 68, 68, 0.15);
        }}
        QPushButton#btnSecundario {{
            background-color: {c['surface1']};
            color: {c['subtext']};
            border: 1px solid {c['surface2']};
        }}
        QPushButton#btnSecundario:hover:!disabled {{
            background-color: {c['surface2']};
            color: {c['text']};
        }}
        QPushButton#chip {{
            background-color: {c['surface']};
            color: {c['text']};
            border: 1px solid {c['surface2']};
            border-radius: 13px;
            padding: 5px 12px;
            font-size: 11px;
            font-weight: 600;
        }}
        QPushButton#chip:hover:!disabled {{
            border-color: {c['blue']};
            color: {c['blue']};
        }}
        QPushButton#btnGhost {{
            background-color: transparent;
            color: {c['subtext']};
            border: 1px solid {c['surface1']};
            padding: 5px 9px;
            font-size: 10px;
            font-weight: 700;
            border-radius: 4px;
            letter-spacing: 0.4px;
        }}
        QPushButton#btnGhost:hover:!disabled {{
            background-color: {c['surface1']};
            color: {c['text']};
            border-color: {c['surface2']};
        }}
        QPushButton#btnGhost:checked {{
            background-color: rgba(56, 189, 248, 0.15);
            color: {c['blue']};
            border-color: {c['blue']};
        }}
        QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
            background-color: {c['mantle']};
            color: {c['text']};
            border: 1px solid {c['surface2']};
            border-radius: 4px;
            padding: 6px 9px;
            font-size: 11px;
            min-height: 18px;
        }}
        QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:hover {{
            border-color: {c['overlay']};
        }}
        QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{
            border: 1px solid {c['blue']};
            background-color: {c['surface']};
        }}
        QComboBox::drop-down {{
            border: none;
            width: 20px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {c['mantle']};
            color: {c['text']};
            border: 1px solid {c['surface2']};
            selection-background-color: {c['surface1']};
            selection-color: {c['blue']};
            padding: 4px;
            outline: none;
        }}
        QSpinBox::up-button, QSpinBox::down-button {{
            background-color: {c['surface1']};
            width: 16px;
            border: none;
        }}
        QCheckBox {{
            color: {c['subtext']};
            font-size: 11px;
            spacing: 6px;
        }}
        QCheckBox::indicator {{
            width: 14px;
            height: 14px;
            border-radius: 3px;
            border: 1px solid {c['surface2']};
            background: {c['mantle']};
        }}
        QCheckBox::indicator:checked {{
            background: {c['blue']};
            border-color: {c['blue']};
        }}
        QTextEdit, QPlainTextEdit {{
            background-color: {c['crust']};
            color: {c['text']};
            border: 1px solid {c['surface1']};
            border-radius: 4px;
            font-family: {MONO_FONT_FAMILY};
            padding: 8px;
            font-size: 11px;
            line-height: 1.4;
        }}
        QTabWidget::pane {{
            border: 1px solid {c['surface1']};
            border-radius: 4px;
            background-color: {c['surface']};
            top: -1px;
        }}
        QTabBar::tab {{
            background-color: {c['mantle']};
            color: {c['overlay']};
            padding: 7px 14px;
            border: 1px solid {c['surface1']};
            border-bottom: none;
            border-top-left-radius: 4px;
            border-top-right-radius: 4px;
            margin-right: 2px;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.5px;
            text-transform: uppercase;
        }}
        QTabBar::tab:selected {{
            background-color: {c['surface']};
            color: {c['blue']};
            border-top: 2px solid {c['blue']};
        }}
        QTabBar::tab:hover:!selected {{
            color: {c['text']};
            background-color: {c['surface1']};
        }}
        QScrollBar:vertical {{
            background: {c['crust']};
            width: 8px;
            margin: 0;
            border-radius: 4px;
        }}
        QScrollBar::handle:vertical {{
            background: {c['surface2']};
            min-height: 20px;
            border-radius: 4px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: {c['overlay']};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
            background: none;
            height: 0;
        }}
        QScrollBar:horizontal {{
            background: {c['crust']};
            height: 8px;
            margin: 0;
            border-radius: 4px;
        }}
        QScrollBar::handle:horizontal {{
            background: {c['surface2']};
            min-width: 20px;
            border-radius: 4px;
        }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
            background: none;
            width: 0;
        }}
        QToolTip {{
            background-color: {c['mantle']};
            color: {c['text']};
            border: 1px solid {c['surface2']};
            padding: 5px 8px;
            border-radius: 3px;
            font-size: 11px;
        }}
        QSplitter::handle {{
            background-color: {c['surface1']};
        }}
        QMessageBox {{
            background-color: {c['mantle']};
        }}
    """
