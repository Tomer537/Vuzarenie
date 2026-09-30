from django.shortcuts import render, get_object_or_404
from .models import University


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