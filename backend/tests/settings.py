"""Test settings: a throwaway secret so the production guard in config.settings passes."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-real-secret")

from config.settings import *  # noqa: F403
