"""Early startup hook to safely patch Starlette's StaticFiles.__call__.
This file is imported by Python's site module when the interpreter starts if
it's found on sys.path (project root is on sys.path when running streamlit).
It ensures StaticFiles ignores non-HTTP ASGI scopes (e.g., websockets).
"""
try:
    from starlette.staticfiles import StaticFiles
    _orig_static_call = StaticFiles.__call__

    async def _safe_static_call(self, scope, receive, send):
        # Only handle HTTP scopes; ignore others to avoid assertion errors
        if scope.get("type") != "http":
            return
        return await _orig_static_call(self, scope, receive, send)

    StaticFiles.__call__ = _safe_static_call
except Exception:
    # If starlette isn't available or patching fails, don't crash startup.
    pass
