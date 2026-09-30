from django.shortcuts import render, get_object_or_404
from .models import University
from django.db.models import Count


def university_detail(request, slug):
    university = get_object_or_404(University, slug=slug)
    programs = (
        university.programs
        .select_related("direction")
        .prefetch_related("scores")
        .order_by("direction__code", "name")
    )
    return render(request, "catalog/university_detail.html", {
        "university": university,
        "programs": programs,
    })


def feed(request):
    universities = University.objects.annotate(programs_count=Count("programs"))
    return render(request, "catalog/feed.html", {"universities": universities})


def home(request):
    universities = University.objects.annotate(
        programs_count=Count("programs")
    ).order_by("-programs_count", "name")[:6]
    return render(request, "home.html", {"universities": universities})