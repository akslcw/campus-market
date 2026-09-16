"""Dialog forms for the moderation actions.

Rejecting and hiding a listing both require a reason, and the reason has to be
typed somewhere. Putting it in a dialog rather than defaulting to something
like "removed by operator" is the whole point: the operator's reason is the
only explanation the seller ever gets, and a default string would make the
audit trail useless while looking complete.
"""

from __future__ import annotations

from django import forms
from django.utils.translation import gettext_lazy as _
from unfold.forms import BaseDialogForm


class ReasonDialogForm(BaseDialogForm):
    reason = forms.CharField(
        label=_("Reason (shown to the seller)"),
        widget=forms.Textarea(attrs={"rows": 4}),
    )

    def clean_reason(self) -> str:
        reason = self.cleaned_data["reason"].strip()
        if not reason:
            raise forms.ValidationError(_("A reason is required."))
        return reason
