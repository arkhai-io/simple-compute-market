"""Request and worker sessions own independent database transactions."""

from sqlalchemy import select

from compute_provisioning_service.db.models import CapacityReleaseCallbackOutbox


def test_closing_a_reader_cannot_erase_another_sessions_pending_write(
    session_factory,
) -> None:
    with session_factory() as writer:
        writer.add(
            CapacityReleaseCallbackOutbox(
                capacity_reservation_id="isolated-reservation",
                request_origin=1_794_821_400,
            )
        )
        writer.flush()
        # Closing the reader rolls back its own transaction while the writer's
        # row is still pending. A shared connection would lose the write.
        with session_factory() as reader:
            observed = reader.scalar(select(CapacityReleaseCallbackOutbox.capacity_reservation_id))
        writer.commit()

    with session_factory() as reader:
        committed = reader.get(CapacityReleaseCallbackOutbox, "isolated-reservation")
        assert committed is not None
        assert committed.request_origin == 1_794_821_400
    assert observed is None
