"""Signals emitted by the accounts domain.

``account_state_changed`` is the hook the realtime layer listens to so that
banning or deactivating an account revokes its live WebSocket connections
(裁决 6: not just at the handshake). It is a project signal, not an allauth one:
allauth knows about logout, it does not know about a project-specific state
column.
"""

from django.dispatch import Signal

# sender = User class; kwargs: user (the account), state (the new state string).
account_state_changed = Signal()
