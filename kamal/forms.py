
from django import forms
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from .models import User


class RegisterForm(UserCreationForm):

    first_name = forms.CharField(
        max_length=150,
        label='نام'
    )

    last_name = forms.CharField(
        max_length=150,
        label='نام خانوادگی'
    )

    school = forms.CharField(
        max_length=150,
        label='نام مدرسه',
        required=False
    )

    phone = forms.CharField(
        max_length=15,
        label='شماره تلفن',
        required=False
    )

    grade = forms.ChoiceField(
        label='پایه تحصیلی',
        choices=[
            ('10', 'دهم'),
            ('11', 'یازدهم'),
            ('12', 'دوازدهم'),
        ]
    )

    study_field = forms.ChoiceField(
        label='رشته تحصیلی',
        choices=[
            ('tajrobi', 'علوم تجربی'),
            ('riazi', 'ریاضی فیزیک'),
        ]
    )

    class Meta:
        model = User
        fields = (
            'first_name',
            'last_name',
            'school',
            'phone',
            'grade',
            'study_field',
            'username',
        )

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = 'student'

        if commit:
            user.save()

        return user


class LoginForm(AuthenticationForm):

    username = forms.CharField(label='نام کاربری')

    password = forms.CharField(
        label='رمز عبور',
        widget=forms.PasswordInput
    )
