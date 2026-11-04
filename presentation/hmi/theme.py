"""Paleta y hoja de estilos centralizada para la HMI en PySide6."""

from __future__ import annotations


COLORS = {
    "base": "#11111b",
    "mantle": "#181825",
    "crust": "#0f0f17",
    "surface": "#1e1e2e",
    "surface1": "#313244",
    "surface2": "#45475a",
    "overlay": "#6c7086",
    "text": "#cdd6f4",
    "subtext": "#a6adc8",
    "blue": "#89b4fa",
    "sapphire": "#74c7ec",
    "green": "#a6e3a1",
    "yellow": "#f9e2af",
    "red": "#f38ba8",
    "maroon": "#eba0ac",
    "teal": "#94e2d5",
    "peach": "#fab387",
    "mauve": "#cba6f7",
    "lavender": "#b4befe",
}

FONT_FAMILY = "'Segoe UI', 'Inter', Arial, sans-serif"
MONO_FONT_FAMILY = "'Cascadia Code', 'Consolas', monospace"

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
            padding: 2px 6px;
        }}
        QMenuBar::item {{
            background: transparent;
            padding: 5px 10px;
            border-radius: 6px;
        }}
        QMenuBar::item:selected {{
            background-color: {c['surface1']};
            color: {c['text']};
        }}
        QMenu {{
            background-color: {c['surface']};
            color: {c['text']};
            border: 1px solid {c['surface1']};
            border-radius: 8px;
            padding: 6px;
        }}
        QMenu::item {{
            padding: 6px 24px 6px 12px;
            border-radius: 5px;
        }}
        QMenu::item:selected {{
            background-color: {c['blue']};
            color: {c['base']};
        }}
        QMenu::separator {{
            height: 1px;
            background: {c['surface1']};
            margin: 4px 8px;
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
        }}
        QLabel {{
            background: transparent;
        }}
        QLabel#tituloApp {{
            font-size: 19px;
            font-weight: 800;
            color: {c['text']};
        }}
        QLabel#subtituloApp {{
            font-size: 11px;
            color: {c['overlay']};
        }}
        QLabel#cardTitle {{
            font-size: 10px;
            font-weight: 800;
            color: {c['subtext']};
            letter-spacing: 0.8px;
        }}
        QLabel#cardValue {{
            font-size: 24px;
            font-weight: 900;
        }}
        QLabel#cardDetalle {{
            font-size: 10px;
            color: {c['overlay']};
        }}
        QLabel#cardStats {{
            font-size: 10px;
            color: {c['subtext']};
        }}
        QLabel#estadoPill {{
            border-radius: 8px;
            padding: 2px 8px;
            font-size: 9px;
            font-weight: 800;
            letter-spacing: 0.4px;
        }}
        QLabel#estadoPill[estado="ok"] {{
            background-color: rgba(166, 227, 161, 0.16);
            color: {c['green']};
        }}
        QLabel#estadoPill[estado="warn"] {{
            background-color: rgba(249, 226, 175, 0.16);
            color: {c['yellow']};
        }}
        QLabel#estadoPill[estado="critical"] {{
            background-color: rgba(243, 139, 168, 0.18);
            color: {c['red']};
        }}
        QLabel#estadoPill[estado="neutral"] {{
            background-color: rgba(108, 112, 134, 0.18);
            color: {c['subtext']};
        }}
        QLabel#estadoPill[estado="offline"] {{
            background-color: rgba(108, 112, 134, 0.14);
            color: {c['overlay']};
        }}
        QLabel#statusBadge {{
            border-radius: 7px;
            padding: 5px 10px;
            font-size: 10px;
            font-weight: 800;
            letter-spacing: 0.4px;
        }}
        QLabel#statusBadge[nivel="ok"] {{
            background-color: rgba(166, 227, 161, 0.16);
            color: {c['green']};
        }}
        QLabel#statusBadge[nivel="info"] {{
            background-color: rgba(137, 180, 250, 0.16);
            color: {c['blue']};
        }}
        QLabel#statusBadge[nivel="warn"] {{
            background-color: rgba(249, 226, 175, 0.16);
            color: {c['yellow']};
        }}
        QLabel#statusBadge[nivel="critical"] {{
            background-color: rgba(243, 139, 168, 0.20);
            color: {c['red']};
        }}
        QLabel#statusBadge[nivel="neutral"] {{
            background-color: {c['surface1']};
            color: {c['subtext']};
        }}
        QLabel#statusBadge[nivel="offline"] {{
            background-color: rgba(108, 112, 134, 0.14);
            color: {c['overlay']};
        }}
        QGroupBox {{
            color: {c['blue']};
            font-weight: 700;
            font-size: 12px;
            border: 1px solid {c['surface1']};
            border-radius: 12px;
            margin-top: 12px;
            padding-top: 16px;
            background-color: {c['surface']};
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 14px;
            padding: 0 6px;
        }}
        QFrame#metricCard {{
            background-color: {c['surface']};
            border: 1px solid {c['surface1']};
            border-radius: 12px;
        }}
        QFrame#kpiTile {{
            background-color: {c['mantle']};
            border: 1px solid {c['surface1']};
            border-radius: 10px;
        }}
        QLabel#kpiTitle {{
            font-size: 9px;
            font-weight: 800;
            color: {c['overlay']};
            letter-spacing: 0.6px;
        }}
        QLabel#kpiValue {{
            font-size: 16px;
            font-weight: 800;
            color: {c['text']};
        }}
        QLabel#kpiSub {{
            font-size: 9px;
            color: {c['overlay']};
        }}
        QFrame#banner {{
            border-radius: 8px;
            padding: 8px 10px;
        }}
        QFrame#banner[nivel="info"] {{
            background-color: rgba(137, 180, 250, 0.10);
            border-left: 4px solid {c['blue']};
        }}
        QFrame#banner[nivel="warn"] {{
            background-color: rgba(249, 226, 175, 0.10);
            border-left: 4px solid {c['yellow']};
        }}
        QFrame#banner[nivel="critical"] {{
            background-color: rgba(243, 139, 168, 0.12);
            border-left: 4px solid {c['red']};
        }}
        QLabel#bannerIcon {{
            font-size: 15px;
            font-weight: 900;
        }}
        QLabel#bannerTexto {{
            font-size: 11px;
            font-weight: 600;
        }}
        QLabel#toast {{
            border-radius: 9px;
            padding: 9px 16px;
            font-size: 11px;
            font-weight: 700;
        }}
        QLabel#toast[nivel="info"] {{
            background-color: {c['blue']};
            color: {c['base']};
        }}
        QLabel#toast[nivel="ok"] {{
            background-color: {c['green']};
            color: {c['base']};
        }}
        QLabel#toast[nivel="warn"] {{
            background-color: {c['yellow']};
            color: {c['base']};
        }}
        QLabel#toast[nivel="critical"] {{
            background-color: {c['red']};
            color: {c['base']};
        }}
        QPushButton {{
            background-color: {c['blue']};
            color: {c['base']};
            font-weight: 700;
            border-radius: 8px;
            padding: 9px 14px;
            border: none;
        }}
        QPushButton:hover:!disabled {{
            background-color: {c['lavender']};
        }}
        QPushButton:pressed:!disabled {{
            background-color: {c['sapphire']};
        }}
        QPushButton:disabled {{
            background-color: {c['surface1']};
            color: {c['overlay']};
        }}
        QPushButton#btnEmergencia {{
            background-color: {c['red']};
            color: {c['base']};
            font-size: 12px;
            font-weight: 900;
            border-radius: 9px;
            padding: 11px 14px;
        }}
        QPushButton#btnEmergencia:hover:!disabled {{
            background-color: {c['maroon']};
        }}
        QPushButton#btnReset {{
            background-color: {c['surface1']};
            color: {c['red']};
            border: 1px solid {c['red']};
        }}
        QPushButton#btnReset:hover:!disabled {{
            background-color: rgba(243, 139, 168, 0.14);
        }}
        QPushButton#btnSecundario {{
            background-color: {c['surface1']};
            color: {c['subtext']};
        }}
        QPushButton#btnSecundario:hover:!disabled {{
            background-color: {c['surface2']};
            color: {c['text']};
        }}
        QPushButton#btnGhost {{
            background-color: transparent;
            color: {c['subtext']};
            border: 1px solid {c['surface1']};
            padding: 5px 10px;
            font-size: 10px;
            font-weight: 700;
            border-radius: 7px;
        }}
        QPushButton#btnGhost:hover:!disabled {{
            background-color: {c['surface1']};
            color: {c['text']};
        }}
        QPushButton#btnGhost:checked {{
            background-color: rgba(137, 180, 250, 0.18);
            color: {c['blue']};
            border-color: {c['blue']};
        }}
        QComboBox, QSpinBox, QDoubleSpinBox {{
            background-color: {c['surface1']};
            color: {c['text']};
            border: 1px solid {c['surface2']};
            border-radius: 8px;
            padding: 6px 10px;
            font-size: 11px;
            min-height: 18px;
        }}
        QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{
            border-color: {c['overlay']};
        }}
        QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
            border: 1px solid {c['blue']};
            background-color: {c['surface']};
        }}
        QComboBox::drop-down {{
            border: none;
            width: 22px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {c['surface']};
            color: {c['text']};
            border: 1px solid {c['surface1']};
            selection-background-color: {c['blue']};
            selection-color: {c['base']};
            padding: 4px;
            outline: none;
        }}
        QSpinBox::up-button, QSpinBox::down-button {{
            background-color: {c['surface2']};
            width: 16px;
            border: none;
        }}
        QCheckBox {{
            color: {c['subtext']};
            font-size: 11px;
            spacing: 7px;
        }}
        QCheckBox::indicator {{
            width: 15px;
            height: 15px;
            border-radius: 4px;
            border: 1px solid {c['surface2']};
            background: {c['surface1']};
        }}
        QCheckBox::indicator:checked {{
            background: {c['blue']};
            border-color: {c['blue']};
        }}
        QTextEdit, QPlainTextEdit {{
            background-color: {c['crust']};
            color: {c['subtext']};
            border: 1px solid {c['surface1']};
            border-radius: 8px;
            font-family: {MONO_FONT_FAMILY};
            padding: 7px;
            font-size: 11px;
        }}
        QTabWidget::pane {{
            border: 1px solid {c['surface1']};
            border-radius: 8px;
            background-color: {c['surface']};
            top: -1px;
        }}
        QTabBar::tab {{
            background-color: {c['mantle']};
            color: {c['overlay']};
            padding: 7px 14px;
            border: 1px solid {c['surface1']};
            border-bottom: none;
            border-top-left-radius: 7px;
            border-top-right-radius: 7px;
            margin-right: 2px;
            font-size: 11px;
            font-weight: 700;
        }}
        QTabBar::tab:selected {{
            background-color: {c['surface']};
            color: {c['blue']};
        }}
        QTabBar::tab:hover:!selected {{
            color: {c['text']};
        }}
        QScrollBar:vertical {{
            background: {c['mantle']};
            width: 10px;
            margin: 2px;
            border-radius: 5px;
        }}
        QScrollBar::handle:vertical {{
            background: {c['surface2']};
            min-height: 24px;
            border-radius: 5px;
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
            background: {c['mantle']};
            height: 10px;
            margin: 2px;
            border-radius: 5px;
        }}
        QScrollBar::handle:horizontal {{
            background: {c['surface2']};
            min-width: 24px;
            border-radius: 5px;
        }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
            background: none;
            width: 0;
        }}
        QToolTip {{
            background-color: {c['surface']};
            color: {c['text']};
            border: 1px solid {c['surface2']};
            padding: 5px;
            border-radius: 5px;
        }}
        QSplitter::handle {{
            background-color: {c['surface1']};
        }}
        QMessageBox {{
            background-color: {c['surface']};
        }}
    """
