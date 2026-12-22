"""XML written with the prefixes its readers expect.

ElementTree keeps one table of prefixes for the whole program, and a namespace holds the
empty one until another takes it. A diagram's SVG written after a layer's KML left the next
KML as `<ns0:kml>`, which this app's own import refused. So the prefixes are given again
each time, with the writing, under one lock.
"""

from __future__ import annotations

import threading
from typing import Any
from xml.etree import ElementTree

_table = threading.Lock()


def written(root: ElementTree.Element, names: dict[str, str], **options: Any) -> Any:
    """`ElementTree.tostring`, `names` giving the namespace each prefix stands for."""
    with _table:
        for prefix, namespace in names.items():
            ElementTree.register_namespace(prefix, namespace)
        return ElementTree.tostring(root, **options)
