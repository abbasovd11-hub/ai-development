from .models import ActionLog


def log_action(
    *,
    actor,
    action: str,
    target_model: str,
    target_id: int | None = None,
    appointment=None,
    details: dict | None = None,
) -> ActionLog:
    resolved_actor = actor if getattr(actor, "is_authenticated", False) else None
    return ActionLog.objects.create(
        actor=resolved_actor,
        action=action,
        target_model=target_model,
        target_id=target_id,
        appointment=appointment,
        details=details or {},
    )