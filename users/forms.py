from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
)
from django.core.exceptions import ValidationError

from authentication.forms import INPUT_CLASSES
from authentication.models import validate_institutional_email

User = get_user_model()


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = (
            "first_name",
            "last_name",
            "email",
            "contact_number",
            "department",
            "institutional_id",
        )
        labels = {
            "department": "Institution / Department",
            "institutional_id": "Institutional ID",
        }
        help_texts = {
            "department": "Enter your institutional department or affiliation.",
            "institutional_id": "Enter your student or employee institutional ID.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        self.fields["department"].widget.attrs["placeholder"] = (
            "e.g., Engineering or Student Affairs"
        )
        self.fields["institutional_id"].widget.attrs["placeholder"] = (
            "e.g., Student or employee ID"
        )
        for field in self.fields.values():
            field.widget.attrs["class"] = INPUT_CLASSES

    def clean_department(self):
        return self.cleaned_data["department"].strip()

    def clean_institutional_id(self):
        inst_id = self.cleaned_data["institutional_id"].strip()
        if inst_id:
            qs = User.objects.filter(institutional_id=inst_id)
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise ValidationError(
                    "This institutional ID is already registered to another account."
                )
        return inst_id

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        validate_institutional_email(email)
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("This email is already used by another account.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = user.email  # login uses the email
        if commit:
            user.save()
        return user


class UserRoleForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("role",)


class LabTracePasswordResetForm(PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        email_field = self.fields["email"]
        email_field.label = "Institutional Email"
        email_field.help_text = (
            "We'll send a secure reset link to your registered @cit.edu email."
        )
        email_field.widget.attrs.update(
            {
                "class": INPUT_CLASSES,
                "placeholder": "name@cit.edu",
                "autocomplete": "email",
                "autofocus": True,
            }
        )

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


def _style_new_password_fields(fields):
    fields["new_password1"].label = "New Password"
    fields["new_password1"].help_text = (
        "At least 8 characters. Avoid common words or all-numeric passwords."
    )
    fields["new_password1"].widget.attrs.update(
        {
            "class": INPUT_CLASSES,
            "placeholder": "Create a new password",
            "autocomplete": "new-password",
        }
    )
    fields["new_password2"].label = "Confirm New Password"
    fields["new_password2"].widget.attrs.update(
        {
            "class": INPUT_CLASSES,
            "placeholder": "Confirm your new password",
            "autocomplete": "new-password",
        }
    )


class LabTraceSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_new_password_fields(self.fields)


class LabTracePasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["old_password"].label = "Current Password"
        self.fields["old_password"].widget.attrs.update(
            {
                "class": INPUT_CLASSES,
                "placeholder": "Enter your current password",
                "autocomplete": "current-password",
            }
        )
        _style_new_password_fields(self.fields)