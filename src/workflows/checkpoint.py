"""Synchronous LangGraph superstep snapshots on the scoped business engine."""

from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple
from sqlalchemy import delete, select

from src.core.exceptions import ResourceNotFoundError
from src.database.engine import transaction
from src.database.models import Snapshot


class ScopedSaver(BaseCheckpointSaver):
    def __init__(self, run):
        super().__init__()
        self.run = run

    def check(self, config):
        if config["configurable"]["thread_id"] != self.run.w.id or config["configurable"].get(
            "checkpoint_ns", ""
        ):
            raise ResourceNotFoundError()

    def get_tuple(self, config):
        self.check(config)
        with transaction(self.run.engine) as db:
            w = self.run.current(db, False)
            stmt = select(Snapshot).filter_by(**self.run.owner, workflow_id=w.id)
            cid = config["configurable"].get("checkpoint_id")
            if cid:
                stmt = stmt.where(Snapshot.id == cid)
            row = db.scalar(stmt.order_by(Snapshot.id.desc()).limit(1))
            if row is None:
                return None
            cp = self.serde.loads_typed((row.encoding, row.payload))
            return CheckpointTuple(
                {"configurable": {"thread_id": w.id, "checkpoint_ns": "", "checkpoint_id": row.id}},
                cp,
                row.info,
                None,
                [],
            )

    def put(self, config, checkpoint, metadata, new_versions):
        self.check(config)
        encoding, payload = self.serde.dumps_typed(checkpoint)
        with transaction(self.run.engine, write=True) as db:
            w = self.run.current(db)
            db.add(
                Snapshot(
                    **self.run.owner,
                    workflow_id=w.id,
                    id=checkpoint["id"],
                    encoding=encoding,
                    payload=payload,
                    info={k: metadata[k] for k in ("step", "source", "parents") if k in metadata},
                )
            )
            db.flush()
            stale = (
                select(Snapshot.id)
                .filter_by(**self.run.owner, workflow_id=w.id)
                .order_by(Snapshot.id.desc())
                .offset(self.run.limits.snapshots)
            )
            db.execute(
                delete(Snapshot)
                .where(Snapshot.id.in_(stale))
                .execution_options(synchronize_session=False)
            )
        return {
            "configurable": {
                "thread_id": self.run.w.id,
                "checkpoint_ns": "",
                "checkpoint_id": checkpoint["id"],
            }
        }

    def put_writes(self, config, writes, task_id, task_path=""):
        # Only whole supersteps are durable. A failed wave is retried as a unit.
        # Independent waves are read-only, each mutation runs alone with a durable key.
        self.check(config)
