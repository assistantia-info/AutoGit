"""autogit -- CLI Python universelle pour Git (standalone).

Version standalone extraite d'Electra. Aucune dependance externe.
Aucune dependance Electra. Operations git via subprocess direct.

Principes :
- Securite absolue : la CLI ne supprime JAMAIS de fichiers du disque local.
- Multi-plateforme : Windows, Linux, macOS (Python pur).
- Menu interactif + CLI direct + mode --auto (cron-friendly).
"""

__version__ = "0.1.0"
__author__ = "Fabrice (Electra project)"
__license__ = "MIT"

__all__ = ["__version__", "__author__", "__license__"]