from django import forms
from django.db import transaction

from authentication.forms import INPUT_CLASSES

from .models import (
    Asset,
    CONDITION_CHOICES,
    Condition,
    EquipmentLog,
    Room,
    derive_room_prefix,
)


class BorrowForm(forms.ModelForm):
    class Meta:
        model = EquipmentLog
        fields = ("asset", "pre_condition")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["asset"].queryset = Asset.objects.filter(
            availability_status=Asset.Availability.AVAILABLE
        ).order_by("asset_code")
        self.fields["asset"].empty_label = "Select equipment..."
        self.fields["pre_condition"].choices = [
            ("", "Select condition...")
        ] + list(CONDITION_CHOICES)
        self.fields["pre_condition"].label = "Condition before borrowing"

        for field in self.fields.values():
            field.widget.attrs["class"] = INPUT_CLASSES


class ReturnForm(forms.ModelForm):
    class Meta:
        model = EquipmentLog
        fields = ("post_condition",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["post_condition"].required = True
        self.fields["post_condition"].choices = [
            ("", "Select condition...")
        ] + list(CONDITION_CHOICES)
        self.fields["post_condition"].label = "Condition on return"

        for field in self.fields.values():
            field.widget.attrs["class"] = INPUT_CLASSES


class AssetForm(forms.ModelForm):
    class Meta:
        model = Asset
        fields = ("room", "name", "availability_status")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["room"].queryset = Room.objects.filter(
            is_active=True
        ).order_by("name")
        self.fields["room"].empty_label = "Select a room..."
        if self.instance.pk:
            self.fields["room"].required = True
            self.fields["room"].help_text = (
                "Changing rooms does not change the asset code."
            )
        status = self.fields["availability_status"]
        if (
            self.instance.pk
            and self.instance.availability_status == Asset.Availability.BORROWED
        ):
            status.disabled = True
            status.help_text = (
                "Currently borrowed. Status changes when it is returned."
            )
        else:
            status.choices = [
                choice
                for choice in Asset.Availability.choices
                if choice[0] != Asset.Availability.BORROWED
            ]
        for field in self.fields.values():
            field.widget.attrs["class"] = INPUT_CLASSES

    def clean_room(self):
        room = self.cleaned_data.get("room")
        if not self.instance.pk and room is None:
            raise forms.ValidationError(
                "Select a room to generate the asset code."
            )
        return room

    def clean(self):
        cleaned = super().clean()
        room = cleaned.get("room")
        if self.instance.pk and room is not None:
            duplicate = Asset.objects.filter(
                room__building=room.building,
                asset_code=self.instance.asset_code,
            ).exclude(pk=self.instance.pk)
            if duplicate.exists():
                self.add_error(
                    "room",
                    f"An asset with code {self.instance.asset_code} already exists in {room.building}.",
                )
        return cleaned

    def save(self, commit=True):
        asset = super().save(commit=False)
        if not asset.pk:
            if asset.room is None:
                raise ValueError("A room is required to create an asset.")

            with transaction.atomic():
                asset.asset_code = Asset.generate_code_for_room(asset.room_id)
                if commit:
                    asset.save()
        elif commit:
            asset.save()
        return asset


class RoomForm(forms.ModelForm):
    class Meta:
        model = Room
        fields = (
            "building",
            "name",
            "code_prefix",
            "lab_type",
            "capacity",
            "is_active",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["building"].choices = [
            ("", "Select a building..."),
            *Room.Building.choices,
        ]
        self.fields["building"].required = True
        self.fields["code_prefix"].required = False
        self.fields["code_prefix"].help_text = (
            "Optional. If blank, a prefix is derived from the room name."
        )
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = (
                    "h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                )
            else:
                field.widget.attrs["class"] = INPUT_CLASSES

    def clean_building(self):
        building = (self.cleaned_data.get("building") or "").strip().upper()
        if building not in Room.Building.values:
            raise forms.ValidationError("Select a valid building.")
        return building

    def clean_name(self):
        return self.cleaned_data["name"].strip()

    def clean_code_prefix(self):
        prefix = (self.cleaned_data.get("code_prefix") or "").strip().upper()
        if prefix:
            return prefix
        return derive_room_prefix(self.cleaned_data.get("name", ""))

    def clean(self):
        cleaned = super().clean()
        building = cleaned.get("building")
        name = cleaned.get("name")
        prefix = cleaned.get("code_prefix")

        if building and name:
            dup_name = Room.objects.filter(building=building, name__iexact=name)
            if self.instance.pk:
                dup_name = dup_name.exclude(pk=self.instance.pk)
            if dup_name.exists():
                self.add_error(
                    "name",
                    f"A room named '{name}' already exists in {building}.",
                )

        if building and prefix:
            dup_prefix = Room.objects.filter(
                building=building, code_prefix__iexact=prefix
            )
            if self.instance.pk:
                dup_prefix = dup_prefix.exclude(pk=self.instance.pk)
            if dup_prefix.exists():
                self.add_error(
                    "code_prefix",
                    f"Room prefix '{prefix}' is already in use in {building}.",
                )
        return cleaned
