from pathlib import Path
from tempfile import TemporaryDirectory

from backend.storage import db, seed_billing


def ensure_demo(path: Path) -> None:
    """Initialize a fresh deployment without reseeding an existing database."""
    if path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder) / path.name
        db.seed(staged)
        seed_billing.install(staged)
        # Publish only the complete file, without replacing another worker's DB.
        try:
            path.hardlink_to(staged)
        except FileExistsError:
            if not path.is_file():
                raise
