from django.shortcuts import redirect, render


def landing_view(request):
    """Show the public LabTrace landing page to guests; redirect signed-in users to their dashboard."""
    if request.user.is_authenticated:
        return redirect("dashboard:home")
    return render(request, "landing.html")
