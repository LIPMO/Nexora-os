"""Shared execution context passed to domain modules."""
from __future__ import annotations

from dataclasses import dataclass, field

from .paths import Paths, get_paths
from .runner import Runner


@dataclass
class Context:
    paths: Paths = field(default_factory=get_paths)
    runner: Runner = field(default_factory=Runner)
