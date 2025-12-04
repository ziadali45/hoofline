"""Transport & box hire: public facade over the transport modules.

Implementation lives in :mod:`hoofline.vehicles`,
:mod:`hoofline.hire_boxes`, :mod:`hoofline.transport_bookings`,
:mod:`hoofline.transport_legs`, :mod:`hoofline.transport_charges`,
:mod:`hoofline.transport_lifecycle`, and
:mod:`hoofline.transport_report`; see ``docs/transport.md``.
"""

from __future__ import annotations

from hoofline.hire_boxes import (
    add_hire_box,
    get_hire_box,
    list_hire_boxes,
    set_hire_box_rate,
    set_hire_box_status,
)
from hoofline.transport_bookings import (
    add_booking_box,
    add_booking_horse,
    book_transport,
    get_booking,
    list_bookings,
)
from hoofline.transport_charges import show_charge
from hoofline.transport_common import (
    BOOKING_STATUSES,
    BOOKING_TRANSITIONS,
    CHARGE_CODES,
    DRIVER_ROLES,
    HIRE_BOX_STATUSES,
    HIRE_BOX_TRANSITIONS,
    PURPOSES,
    VEHICLE_KINDS,
    VEHICLE_STATUSES,
    VEHICLE_TRANSITIONS,
    bp_share_cents,
    cancellation_bp,
    hire_days,
    mileage_cents,
    split_cents,
)
from hoofline.transport_legs import add_leg, booking_legs
from hoofline.transport_lifecycle import (
    cancel_booking,
    complete_booking,
    confirm_booking,
    no_show_booking,
    note_booking,
    start_booking,
)
from hoofline.transport_report import manifest, transport_health, transport_metrics
from hoofline.vehicles import (
    add_vehicle,
    get_vehicle,
    list_vehicles,
    set_vehicle_rates,
    set_vehicle_status,
)

# Facade: every imported name above is the public surface.
__all__ = sorted(name for name in globals() if not name.startswith("_"))
