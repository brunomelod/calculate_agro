import os
from pathlib import Path
from dotenv import load_dotenv

def _safe_load_dotenv():
    """
    Carrega variáveis do .env sem quebrar a aplicação caso o arquivo esteja
    inacessível (ex.: permissões/arquivos em iCloud/ambiente restrito).
    """
    try:
        project_root = Path(__file__).parent.parent
        dotenv_path = project_root / ".env"
        if dotenv_path.exists():
            load_dotenv(dotenv_path=str(dotenv_path))
        else:
            load_dotenv()
    except PermissionError:
        # Continua apenas com variáveis de ambiente já exportadas no sistema
        pass
    except Exception:
        # Evita que problemas no dotenv derrubem o servidor
        pass


_safe_load_dotenv()

SENTINEL_HUB_CLIENT_ID = os.getenv("SENTINEL_HUB_CLIENT_ID", "")
SENTINEL_HUB_CLIENT_SECRET = os.getenv("SENTINEL_HUB_CLIENT_SECRET", "")

