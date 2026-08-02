"""WhatsApp — deliberately not implemented yet.

The region is waiting on Meta Business verification (ADR-0002). This file exists so the
shape of the work is visible and so nothing above the channel layer has to change when
approval arrives: fill in ``send`` against the Cloud API, add ``whatsapp`` to the
``channel-order`` setting, and every invitation, nudge and reminder starts flowing there.

``address_for`` already works — the numbers are in the roster — so the moment ``send``
is real, 65 teachers are reachable. Until then it refuses loudly rather than pretending
to have delivered, and delivery falls through to the next channel in the order.
"""

from .base import BaseChannel


class WhatsAppChannel(BaseChannel):
    name = "whatsapp"

    def address_for(self, person):
        return person.whatsapp_number or ""

    def send(self, message, address):
        raise NotImplementedError(
            "WhatsApp sending is not built yet — awaiting Meta Business approval"
        )
