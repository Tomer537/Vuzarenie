from django import forms

from apps.scores.models import Subject

from . import services


class ExamsForm(forms.Form):
    """Баллы ЕГЭ: по полю на каждый предмет. Пустое поле — «не сдаю»."""

    # Ошибки короткие: блок баллов пишет их текстом прямо под числом (components/_exams_inline.html)
    SCORE_ERRORS = {"min_value": "От 0 до 100", "max_value": "От 0 до 100", "invalid": "Введите число"}
    BONUS_ERRORS = {"min_value": f"От 0 до {services.MAX_BONUS}", "max_value": f"От 0 до {services.MAX_BONUS}",
                    "invalid": "Введите число"}

    bonus = forms.IntegerField(
        label="Достижения", min_value=0, max_value=services.MAX_BONUS,
        required=False, initial=0, error_messages=BONUS_ERRORS,
        help_text="До 10 баллов за достижения: например, ГТО или аттестат с отличием.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.subjects = list(Subject.objects.filter(is_ege=True))
        for subject in self.subjects:
            self.fields[self.field_name(subject)] = forms.IntegerField(
                label=subject.name, min_value=0, max_value=100, required=False, error_messages=self.SCORE_ERRORS,
                widget=forms.NumberInput(attrs={"placeholder": "—", "inputmode": "numeric"}),
            )

    @staticmethod
    def field_name(subject):
        return f"subject_{subject.code}"

    def subject_fields(self):
        """Поля предметов по порядку — для цикла в шаблоне: {% for field in form.subject_fields %}."""
        return [self[self.field_name(s)] for s in self.subjects]

    @classmethod
    def initial_from(cls, exams):
        initial = {f"subject_{code}": score for code, score in exams["scores"].items()}
        initial.update(bonus=exams["bonus"])
        return initial

    def clean(self):
        data = super().clean()
        names = [self.field_name(s) for s in self.subjects]
        # Поле с ошибкой (например, 120) тоже считается заполненным: у него уже есть своё сообщение
        filled = any(data.get(n) is not None or n in self.errors for n in names)
        if not filled:
            raise forms.ValidationError("Укажите балл хотя бы по одному предмету.")
        return data

    def exams(self):
        """Очищенные данные в виде {"scores": {...}, "bonus": n}."""
        data = self.cleaned_data
        scores = {
            s.code: data[self.field_name(s)]
            for s in self.subjects if data.get(self.field_name(s)) is not None
        }
        return {"scores": scores, "bonus": data.get("bonus") or 0}


class PodborForm(forms.Form):
    """Фильтры подбора. Работает через GET, поэтому ссылкой на подбор можно поделиться."""

    PLACE_CHOICES = [("any", "Бюджет и платное"), ("budget", "Только бюджет"), ("paid", "Только платное")]

    areas = forms.MultipleChoiceField(label="Области", required=False, widget=forms.CheckboxSelectMultiple)
    only_areas = forms.BooleanField(label="Только выбранные области", required=False)
    city = forms.ChoiceField(label="Город", required=False)
    unis = forms.MultipleChoiceField(label="Вузы", required=False)
    place = forms.ChoiceField(label="Бюджет или платное", choices=PLACE_CHOICES, required=False, initial="any")
    max_fee = forms.IntegerField(
        label="Стоимость до, ₽ в год", min_value=0, required=False,
        widget=forms.NumberInput(attrs={"step": 10000, "placeholder": "без ограничения"}),
    )

    def __init__(self, *args, area_options=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["areas"].choices = services.area_choices(area_options)
        self.fields["city"].choices = [("", "Любой город")] + [(c, c) for c in services.program_cities()]
        self.fields["unis"].choices = [(u["slug"], u["name"]) for u in services.university_options()]

    def filters(self):
        """Параметры для services.podbor() (форма уже проверена)."""
        data = self.cleaned_data
        return {
            "area_codes": data.get("areas") or [],
            # Отмеченные области всегда сужают список — и в ссылках без only_areas (/podbor/?areas=it): фраза и выдача
            # совпадают. Поле only_areas остаётся, чтобы старые ссылки с only_areas=on работали
            "only_areas": True,
            "city": data.get("city") or "",
            "uni_slugs": data.get("unis") or [],
            "place": data.get("place") or "any",
            "max_fee": data.get("max_fee"),
        }
