import logging
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from access_logging.models import LabVisit
from authentication.models import User
from incidents.models import Incident
from incidents.services import create_equipment_return_incident
from users.decorators import forbidden_response, role_required

logger = logging.getLogger(__name__)

from .forms import AssetForm, BorrowForm, ReturnForm
from .models import Asset, Condition, EquipmentLog
from .filters import filter_assets, filter_context
from .room_scope import borrow_scope, check_borrow_allowed, is_unrestricted, scope_assets

# What happens to the asset depending on its condition on return
RETURN_STATUS = {
    Condition.GOOD: Asset.Availability.AVAILABLE,
    Condition.DAMAGED: Asset.Availability.MAINTENANCE,
    Condition.MALFUNCTIONING: Asset.Availability.MAINTENANCE,
    Condition.MISSING: Asset.Availability.MISSING,
}


@login_required
def inventory_view(request):
    scope = borrow_scope(request.user)
    qs = filter_assets(request, Asset.objects.all(), scope=scope)
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")

    if status in Asset.Availability.values:
        qs = qs.filter(availability_status=status)

    page_obj = Paginator(qs, 15).get_page(request.GET.get("page"))

    # Who currently holds the borrowed items on this page
    open_logs = EquipmentLog.objects.filter(
        asset__in=list(page_obj), returned_at__isnull=True
    ).select_related("visit__user")
    holders = {log.asset_id: log for log in open_logs}
    for asset in page_obj:
        asset.open_log = holders.get(asset.pk)

    params = request.GET.copy()
    params.pop("page", None)
    if scope.restricted:
        params.pop("room", None)

    return render(
        request,
        "equipment/inventory.html",
        {
            "page_obj": page_obj,
            "q": q,
            "status": status,
            "statuses": Asset.Availability.choices,
            "querystring": params.urlencode(),
            "scope": scope,
            "show_room_filter": not scope.restricted,
            "can_borrow": scope.visit is not None
            and (not scope.restricted or scope.room is not None),
            **filter_context(request, scope),
        },
    )


@login_required
def borrow_view(request):
    scope = borrow_scope(request.user)
    visit = scope.visit
    if not visit:
        messages.error(request, "Check in to a lab before borrowing equipment.")
        return redirect("access_logging:check_in")

    if request.method == "POST":
        form = BorrowForm(request.POST)
        form.fields["asset"].queryset = scope_assets(
            scope, form.fields["asset"].queryset
        )
        if form.is_valid():
            try:
                with transaction.atomic():
                    asset = Asset.objects.select_for_update().get(
                        pk=form.cleaned_data["asset"].pk
                    )
                    if asset.availability_status != Asset.Availability.AVAILABLE:
                        form.add_error("asset", "This item was just taken by someone else.")
                    elif not check_borrow_allowed(scope, asset)[0]:
                        form.add_error(
                            "asset",
                            check_borrow_allowed(scope, asset)[1],
                        )
                    elif form.cleaned_data["pre_condition"] in (
                        Condition.DAMAGED,
                        Condition.MALFUNCTIONING,
                        Condition.MISSING,
                    ):
                        asset.availability_status = (
                            Asset.Availability.MISSING
                            if form.cleaned_data["pre_condition"] == Condition.MISSING
                            else Asset.Availability.MAINTENANCE
                        )
                        asset.save(update_fields=["availability_status"])
                        params = urlencode({
                            "visit": visit.pk,
                            "asset": asset.pk,
                            "condition": form.cleaned_data["pre_condition"],
                        })
                        messages.warning(
                            request,
                            f"{asset.asset_code} is defective and cannot be borrowed.",
                        )
                        return redirect(f"{reverse('incidents:new')}?{params}")
                    else:
                        log = form.save(commit=False)
                        log.visit = visit
                        log.asset = asset
                        log.save()
                        asset.availability_status = Asset.Availability.BORROWED
                        asset.save(update_fields=["availability_status"])
                        messages.success(request, f"You borrowed {asset}.")
                        return redirect("equipment:mine")
            except IntegrityError:
                form.add_error("asset", "This item was just taken by someone else.")
    else:
        form = BorrowForm(initial={"asset": request.GET.get("asset")})
        form.fields["asset"].queryset = scope_assets(
            scope, form.fields["asset"].queryset
        )

    return render(request, "equipment/borrow.html", {"form": form, "visit": visit})


def _complete_equipment_return(log_pk, post_condition):
    """Atomically close an open borrow log and update asset availability."""
    with transaction.atomic():
        locked_log = EquipmentLog.objects.select_for_update().get(pk=log_pk)
        asset = Asset.objects.select_for_update().get(pk=locked_log.asset_id)
        if locked_log.returned_at:
            return locked_log, asset, True
        locked_log.post_condition = post_condition
        locked_log.returned_at = timezone.now()
        locked_log.save(update_fields=["post_condition", "returned_at"])
        asset.availability_status = RETURN_STATUS[post_condition]
        asset.save(update_fields=["availability_status"])
        return locked_log, asset, False


@login_required
def return_view(request, pk):
    log = get_object_or_404(
        EquipmentLog.objects.select_related("asset", "visit__user"), pk=pk
    )
    if log.visit.user_id != request.user.pk and not is_unrestricted(request.user):
        return forbidden_response(request)

    if log.returned_at:
        messages.info(request, "This item was already returned.")
        return redirect("equipment:mine")

    if request.method == "POST":
        form = ReturnForm(request.POST, instance=log)
        if form.is_valid():
            entry, asset, already_returned = _complete_equipment_return(
                log.pk, form.cleaned_data["post_condition"]
            )
            if already_returned:
                messages.info(request, "This item was already returned.")
                return redirect("equipment:mine")

            if entry.post_condition == Condition.GOOD:
                messages.success(request, f"{asset.asset_code} returned. Thank you!")
            else:
                messages.warning(
                    request,
                    f"{asset.asset_code} logged as {entry.get_post_condition_display()} "
                    f"and marked {asset.get_availability_status_display()}. "
                    "Consider filing an incident report.",
                )
                params = urlencode({
                    "visit": log.visit_id,
                    "log": log.pk,
                    "asset": asset.pk,
                    "condition": entry.post_condition,
                })
                return redirect(f"{reverse('incidents:new')}?{params}")
            return redirect("equipment:mine")
    else:
        form = ReturnForm(instance=log)

    return render(request, "equipment/return.html", {"form": form, "log": log})


@require_POST
@role_required(User.Role.INSTRUCTOR, User.Role.ADMIN)
def instructor_return_view(request, pk):
    """Allow an Instructor/Admin to mark an active student equipment loan returned."""
    log = get_object_or_404(
        EquipmentLog.objects.select_related("asset", "asset__room", "visit", "visit__user"),
        pk=pk,
    )
    redirect_url = reverse("access_logging:active")
    room_id = (request.POST.get("room") or "").strip()
    if room_id.isdigit():
        redirect_url = f"{redirect_url}?{urlencode({'room': room_id})}"

    post_condition = (request.POST.get("post_condition") or Condition.GOOD).strip()
    if post_condition not in Condition.values:
        messages.error(request, "Select a valid return condition.")
        return redirect(redirect_url)

    with transaction.atomic():
        entry, asset, already_returned = _complete_equipment_return(log.pk, post_condition)
        if already_returned:
            messages.info(request, f"{asset.asset_code} was already marked returned.")
            return redirect(redirect_url)
        incident = create_equipment_return_incident(
            entry, asset, request.user, post_condition
        )

    actor_name = request.user.get_full_name() or request.user.username
    borrower_name = log.visit.user.get_full_name() or log.visit.user.username
    logger.info(
        "Equipment returned by %s (%s): asset=%s log_id=%s borrower=%s condition=%s incident=%s",
        actor_name,
        request.user.role,
        asset.asset_code,
        entry.pk,
        log.visit.user.username,
        post_condition,
        incident.reference if incident else "-",
    )

    if post_condition == Condition.GOOD:
        messages.success(
            request,
            f"{asset.asset_code} ({asset.name}) borrowed by {borrower_name} "
            f"marked as returned by {actor_name}.",
        )
    else:
        messages.warning(
            request,
            f"{asset.asset_code} ({asset.name}) borrowed by {borrower_name} "
            f"marked as {entry.get_post_condition_display()} "
            f"({asset.get_availability_status_display()}) by {actor_name}. "
            f"Incident {incident.reference} logged.",
        )
    return redirect(redirect_url)


@login_required
def my_equipment_view(request):
    mine = EquipmentLog.objects.filter(visit__user=request.user).select_related(
        "asset", "visit", "visit__room"
    )
    current = mine.filter(returned_at__isnull=True)
    history = mine.filter(returned_at__isnull=False)
    page_obj = Paginator(history, 10).get_page(request.GET.get("page"))
    return render(
        request,
        "equipment/my_equipment.html",
        {"current": current, "page_obj": page_obj},
    )


@login_required
def asset_form_view(request, pk=None):
    if not is_unrestricted(request.user):
        return forbidden_response(request)
    asset = get_object_or_404(Asset, pk=pk) if pk else None

    if request.method == "POST":
        form = AssetForm(request.POST, instance=asset)
        if form.is_valid():
            saved = form.save()
            messages.success(request, f"{saved} saved.")
            return redirect("equipment:inventory")
    else:
        form = AssetForm(instance=asset)

    return render(request, "equipment/asset_form.html", {"form": form, "asset": asset})


def _asset_delete_blockers(asset):
    """Return dependency flags determining whether an asset can be safely deleted."""
    has_active_borrow = (
        asset.availability_status == Asset.Availability.BORROWED
        or asset.logs.filter(returned_at__isnull=True).exists()
    )
    has_open_incident = Incident.objects.filter(
        equipment_log__asset=asset,
        status__in=(Incident.Status.REPORTED, Incident.Status.INVESTIGATION),
    ).exists()
    has_loan_history = asset.logs.exists()
    return has_active_borrow, has_open_incident, has_loan_history


@login_required
def asset_delete_view(request, pk):
    """Allow an Admin to delete an unused equipment asset after confirmation."""
    if not is_unrestricted(request.user):
        return forbidden_response(request)

    asset = get_object_or_404(Asset.objects.select_related("room"), pk=pk)

    if request.method == "POST":
        with transaction.atomic():
            locked_asset = Asset.objects.select_for_update().filter(pk=asset.pk).first()
            if locked_asset is None:
                messages.info(request, "This equipment item was already deleted.")
                return redirect("equipment:inventory")

            has_active_borrow, has_open_incident, has_loan_history = (
                _asset_delete_blockers(locked_asset)
            )
            if has_active_borrow:
                messages.error(
                    request,
                    f"Cannot delete {locked_asset.asset_code} because it currently has an active borrow.",
                )
                return redirect("equipment:inventory")
            if has_open_incident:
                messages.error(
                    request,
                    f"Cannot delete {locked_asset.asset_code} because it has open or unresolved incident reports.",
                )
                return redirect("equipment:inventory")
            if has_loan_history:
                messages.error(
                    request,
                    f"Cannot delete {locked_asset.asset_code} because it is referenced by existing borrow records.",
                )
                return redirect("equipment:inventory")

            asset_label = str(locked_asset)
            try:
                locked_asset.delete()
            except (ProtectedError, IntegrityError):
                messages.error(
                    request,
                    f"Cannot delete {locked_asset.asset_code} because it is still referenced by related records.",
                )
                return redirect("equipment:inventory")

        messages.success(request, f"{asset_label} deleted.")
        return redirect("equipment:inventory")

    has_active_borrow, has_open_incident, has_loan_history = _asset_delete_blockers(asset)
    return render(
        request,
        "equipment/asset_confirm_delete.html",
        {
            "asset": asset,
            "has_active_borrow": has_active_borrow,
            "has_open_incident": has_open_incident,
            "has_loan_history": has_loan_history,
            "can_delete": not (
                has_active_borrow or has_open_incident or has_loan_history
            ),
        },
    )