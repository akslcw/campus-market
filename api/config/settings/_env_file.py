"""Load ``api/.env`` into the process environment for the dev/test settings.

This is a module rather than a function because of *when* it has to run. The
settings modules compute ``DATABASES``, ``CACHES`` and ``EMAIL_*`` while
``base`` is being imported, so a call placed after ``from .base import *``
would be too late - by then the values have already been read with their
defaults.

Hence the import order, which matters:

    from . import _env_file  # noqa: F401  - must precede the next line
    from .base import *      # noqa: E402

``environ.Env.read_env`` does not overwrite variables already present in the
environment, so an explicit ``DATABASE_URL=... uv run ...`` still wins over the
file, and a missing ``.env`` is a no-op rather than an error.

Production deliberately does not import this: on a deployed instance the
configuration arrives through the platform's environment, not through a file
that happens to sit next to the code.
"""

from __future__ import annotations

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve(strict=True).parent.parent.parent

environ.Env.read_env(str(BASE_DIR / ".env"))
