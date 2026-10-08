from django import forms

from .models import Comment


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ("text",)
        labels = {"text": "Ваш отзыв"}
        widgets = {"text": forms.Textarea(attrs={"rows": 4, "maxlength": 1000})}

    def clean_text(self):
        text = self.cleaned_data["text"].strip()
        if len(text) < 10:
            raise forms.ValidationError("Комментарий слишком короткий: добавьте хотя бы пару слов по делу.")
        return text
