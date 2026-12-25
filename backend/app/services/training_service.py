"""Runs real PyTorch training in a background thread and records what actually happened."""

import math
import random
import shutil
import threading
import time

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.database.models import Dataset, DatasetExample, TrainingRun, utcnow
from app.database.session import SessionLocal
from app.services.validation_service import canonical, validate_sql

_slot = threading.Lock()
_cancel: dict[int, threading.Event] = {}


def mark_interrupted(session: Session) -> None:
    """Runs cannot survive a restart, so say so instead of leaving them 'running'."""
    session.execute(update(TrainingRun).where(TrainingRun.status.in_(["queued", "running"])).values(
        status="interrupted", error="The server stopped before training finished.", finished_at=utcnow()))
    session.commit()


def readiness(session: Session, dataset: Dataset) -> dict:
    minimum = get_settings().min_training_examples
    rows = session.execute(select(DatasetExample.split, DatasetExample.issue)
                           .where(DatasetExample.dataset_id == dataset.id)).all()
    usable = [s for s, issue in rows if not issue]
    train, validation = usable.count("train"), usable.count("validation")
    problems = []
    if train < minimum:
        problems.append(f"Needs at least {minimum} usable training examples; it has {train}.")
    if validation < 1:
        problems.append("Needs at least 1 usable validation example.")
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except ImportError:
        problems.append("PyTorch is not installed. Run: pip install -r requirements-ml.txt")
    return {"ready": not problems, "problems": problems, "train": train, "validation": validation,
            "test": usable.count("test")}


def start(session: Session, run: TrainingRun) -> None:
    dataset = session.get(Dataset, run.dataset_id)
    state = readiness(session, dataset)
    if not state["ready"]:
        raise AppError("Training cannot start. " + " ".join(state["problems"]), 409, "not_ready")
    session.add(run)
    session.commit()
    _cancel[run.id] = threading.Event()
    threading.Thread(target=_run, args=(run.id,), daemon=True, name=f"training-{run.id}").start()


def cancel(run_id: int) -> bool:
    event = _cancel.get(run_id)
    if event:
        event.set()
    return bool(event)


class _Cancelled(Exception):
    pass


def _run(run_id: int) -> None:
    with _slot, SessionLocal() as session:
        run = session.get(TrainingRun, run_id)
        if run is None:
            return
        folder = get_settings().checkpoints_dir / f"run-{run_id}"

        def log(message: str) -> None:
            run.logs = [*run.logs, {"at": utcnow().isoformat(), "message": message}]
            session.commit()

        try:
            _train(session, run, folder, log, _cancel[run_id])
            run.status = "completed"
        except _Cancelled:
            run.status, run.error = "cancelled", "Stopped by the user."
        except Exception as exc:  # the thread must always record why it ended
            run.status, run.error = "failed", f"{type(exc).__name__}: {str(exc)[:500]}"
        if run.status != "completed":
            run.checkpoint = ""
            shutil.rmtree(folder, ignore_errors=True)
        run.finished_at = utcnow()
        session.commit()
        _cancel.pop(run_id, None)


def _train(session: Session, run: TrainingRun, folder, log, stop: threading.Event) -> None:
    if stop.is_set():
        raise _Cancelled
    run.status = "running"
    session.commit()

    from app.ai.providers.local import pick_device, require_ml, unload

    torch, tf = require_ml()
    from app.ai.seq2seq import GRURunner, HFSeq2Seq

    unload()  # free memory held by an inference model
    params = run.params
    dataset = session.get(Dataset, run.dataset_id)
    rows = session.scalars(select(DatasetExample).where(
        DatasetExample.dataset_id == run.dataset_id, DatasetExample.issue == "").order_by(DatasetExample.id)).all()
    parts = {name: [(r.question, r.sql) for r in rows if r.split == name] for name in ("train", "validation", "test")}
    torch.manual_seed(params["seed"])
    rng = random.Random(params["seed"])
    device = pick_device(torch, params["device"])
    log(f"Training on {device}: {len(parts['train'])} train, {len(parts['validation'])} validation, "
        f"{len(parts['test'])} test examples")

    if run.architecture == "gru_attention":
        runner = GRURunner.create(parts["train"], params, device)
        target = folder / "best.pt"
    else:
        log(f"Loading base model {params['base_model']}")
        runner = HFSeq2Seq.load(tf, params["base_model"], device)
        target = folder / "best"
    folder.mkdir(parents=True, exist_ok=True)
    log(f"Model has {sum(p.numel() for p in runner.model.parameters()):,} parameters")

    optimizer = torch.optim.AdamW(runner.model.parameters(), lr=params["learning_rate"])
    size, best, best_epoch = params["batch_size"], math.inf, 0

    def batches(pairs):
        return [pairs[i:i + size] for i in range(0, len(pairs), size)]

    def mean_loss(pairs) -> float:
        runner.model.eval()
        with torch.inference_mode():
            return sum(float(runner.loss(b)) * len(b) for b in batches(pairs)) / len(pairs)

    for epoch in range(1, params["epochs"] + 1):
        started, total = time.perf_counter(), 0.0
        order = parts["train"][:]
        rng.shuffle(order)
        runner.model.train()
        for batch in batches(order):
            if stop.is_set():
                raise _Cancelled
            optimizer.zero_grad()
            loss = runner.loss(batch)
            if not torch.isfinite(loss):
                raise RuntimeError("The loss became NaN or infinite. Lower the learning rate.")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(runner.model.parameters(), 1.0)
            optimizer.step()
            total += float(loss.detach()) * len(batch)
        validation = mean_loss(parts["validation"])
        improved = validation < best
        if improved:
            best, best_epoch = validation, epoch
            runner.save(target)
            run.checkpoint = str(target)
        run.epochs = [*run.epochs, {
            "epoch": epoch, "train_loss": round(total / len(order), 5), "validation_loss": round(validation, 5),
            "seconds": round(time.perf_counter() - started, 2), "checkpoint": improved}]
        log(f"Epoch {epoch}/{params['epochs']}: train loss {total / len(order):.4f}, validation loss {validation:.4f}"
            + (" (checkpoint saved)" if improved else ""))
    if not run.checkpoint:
        raise RuntimeError("Validation loss was never finite, so no checkpoint was saved.")

    # Score the saved best checkpoint, not the last epoch.
    if run.architecture == "gru_attention":
        from app.ai.seq2seq import load_gru
        runner = load_gru(torch, target, device)
    else:
        runner = HFSeq2Seq.load(tf, target, device)
    split = "test" if parts["test"] else "validation"
    exact = syntax = 0
    blank = {"db_type": dataset.db_type, "database": "", "tables": []}
    for question, expected in parts[split]:
        if stop.is_set():
            raise _Cancelled
        predicted = runner.predict(question)
        syntax += validate_sql(predicted, blank)["checks"]["read_only"]
        form = canonical(predicted, dataset.db_type)
        exact += form is not None and form == canonical(expected, dataset.db_type)
    count = len(parts[split])
    run.metrics = {"split": split, "examples": count, "exact_match": exact / count, "syntax_validity": syntax / count,
                   "best_epoch": best_epoch, "best_validation_loss": round(best, 5)}
    log(f"Finished. Exact match on {split}: {exact}/{count}. Valid syntax: {syntax}/{count}")
