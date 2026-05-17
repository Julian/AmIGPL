"""
Test helpers — build fake ``importlib.metadata`` distributions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from email.message import Message


@dataclass
class FakeDistribution:
    """
    A stand-in for :class:`importlib.metadata.Distribution`.

    We only need the attributes :func:`amigpl._scan.scan` actually reads
    (``metadata``, ``name``, ``version``), so subclassing the real
    :class:`Distribution` would be more ceremony than value.
    """

    name: str
    version: str
    license_expression: str | None = None
    metadata: Message = field(init=False)

    def __post_init__(self):
        msg = Message()
        msg["Name"] = self.name
        msg["Version"] = self.version
        if self.license_expression is not None:
            msg["License-Expression"] = self.license_expression
        self.metadata = msg
