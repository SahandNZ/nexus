"""Explicit provider registry. No dynamic imports from user configuration."""

from . import tailscale

PROVIDERS = {"tailscale": tailscale}
