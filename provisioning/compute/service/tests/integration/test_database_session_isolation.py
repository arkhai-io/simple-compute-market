"""Request and worker sessions own independent database transactions."""

from sqlalchemy import select

from compute_provisioning_service.db.models import LeaseEndReport


def test_closing_a_reader_cannot_erase_another_sessions_pending_write(
    session_factory,
) -> None:
    with session_factory() as writer:
        writer.add(
            LeaseEndReport(
                event_id="isolated-end",
                capacity_reservation_id="isolated-reservation",
                report="{}",
            )
        )
        writer.flush()
        # Closing the reader rolls back its own transaction while the writer's
        # row is still pending. A shared connection would lose the write.
        with session_factory() as reader:
            observed = reader.scalar(select(LeaseEndReport.event_id))
        writer.commit()

    with session_factory() as reader:
        committed = reader.get(LeaseEndReport, "isolated-end")
        assert committed is not None
        assert committed.capacity_reservation_id == "isolated-reservation"
    assert observed is None
