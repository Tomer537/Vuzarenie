from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.catalog.models import University

from .forms import CommentForm
from .models import Comment

# Не больше LIMIT комментариев за последний час от одного пользователя
LIMIT_PER_HOUR = 5
LIMIT_MESSAGE = "Вы отправили слишком много отзывов и ответов за час. Попробуйте позже."
# Текст, который не ушёл (короткий, лимит): {"slug", "parent", "text"} — страница вуза вернёт его в ту же форму
DRAFT_KEY = "comment_draft"


def over_limit(user):
    """Лимит отзывов и ответов за час исчерпан: страница вуза говорит об этом до того, как человек начнёт писать."""
    hour_ago = timezone.now() - timedelta(hours=1)
    return user.comments.filter(created_at__gte=hour_ago).count() >= LIMIT_PER_HOUR


def pop_draft(request, university):
    """Неотправленный текст для этого вуза ({"parent": id исходного отзыва или None, "text"}) — один раз, или None."""
    draft = request.session.pop(DRAFT_KEY, None)
    return draft if draft and draft.get("slug") == university.slug else None


@login_required
@require_POST
def add_comment(request, slug):
    university = get_object_or_404(University, slug=slug)
    back = reverse("university_detail", args=[slug]) + "#reviews"

    # Ответ: parent должен быть видимым комментарием этого же вуза
    parent = None
    parent_id = request.POST.get("parent")
    if parent_id:
        parent = get_object_or_404(
            Comment, pk=parent_id, university=university,
            status__in=[Comment.Status.PUBLISHED, Comment.Status.DELETED],
        )
        parent = parent.parent or parent  # ответ на ответ → к исходному комментарию

    def keep_draft():  # набранный текст не пропадает: страница вуза вернёт его в ту же форму
        request.session[DRAFT_KEY] = {"slug": slug, "parent": parent.pk if parent else None,
                                      "text": request.POST.get("text", "")}

    if over_limit(request.user):  # о лимите говорит сама страница (over_limit), отдельного сообщения не нужно
        keep_draft()
        return redirect(back)
    form = CommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.user = request.user
        comment.university = university
        comment.parent = parent
        comment.save()
        messages.success(request, "Опубликовано.")
    else:
        keep_draft()
        messages.error(request, " ".join(form.errors["text"]))
    return redirect(back)


def _own_comment(request, pk):
    """Только свой и не скрытый модератором комментарий, иначе 404."""
    return get_object_or_404(Comment, pk=pk, user=request.user, status=Comment.Status.PUBLISHED)


@login_required
def edit_comment(request, pk):
    comment = _own_comment(request, pk)
    back = reverse("university_detail", args=[comment.university.slug]) + "#reviews"

    form = CommentForm(request.POST or None, instance=comment)
    if request.method == "POST" and form.is_valid():
        comment = form.save(commit=False)
        comment.edited_at = timezone.now()
        comment.save()
        messages.success(request, "Изменения сохранены.")
        return redirect(back)

    return render(request, "comments/edit.html", {"form": form, "comment": comment, "back": back})


@login_required
@require_POST
def delete_comment(request, pk):
    comment = _own_comment(request, pk)
    back = reverse("university_detail", args=[comment.university.slug]) + "#reviews"
    if comment.replies.exists():
        # На комментарий уже ответили: не удаляем, чтобы не пропали чужие ответы,
        # а оставляем заглушку «Комментарий удалён автором».
        comment.status = Comment.Status.DELETED
        comment.text = ""
        comment.save(update_fields=["status", "text"])
    else:
        comment.delete()
    messages.success(request, "Удалено.")
    return redirect(back)
