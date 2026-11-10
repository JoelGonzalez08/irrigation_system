"""Re-exportación del catálogo de fórmulas agrometeorológicas (F01 a F34) y zonas base."""
from core.models.zona_cultivo import AJI, ALBAHACA, ZonaCultivo  # noqa: F401
from core.models.agro_formulas import *  # noqa: F401,F403

PIMENTON = AJI
RANGOS_PLAUSIBLES["luminosidad"] = (0.0, 120000.0)
